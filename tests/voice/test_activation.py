"""Tests for runtime.activation: settings, the held-key state machine and the wake phrases.

Everything here is pure: settings go to pytest's tmp_path, the key machine is fed events by
hand, and the wake phrases are plain text. The only macOS code (the event tap) is not started,
so no test touches the keyboard, the screen or a file outside tmp_path.
"""
import json
import os
import subprocess
import sys

from runtime import activation
from runtime.activation import Activation, HoldKey, Settings, Wake


# --------------------------------------------------------------------------- settings

def test_settings_round_trip(tmp_path):
    path = tmp_path / "nested" / "settings.json"
    saved = Settings(mode="wake", hold_key="f6", wake={"es": ["hola"]})
    activation.save_settings(saved, str(path))
    assert activation.load_settings(str(path)) == saved


def test_settings_are_written_atomically_with_no_leftovers(tmp_path):
    path = tmp_path / "settings.json"
    activation.save_settings(Settings(mode="always"), str(path))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["settings.json"]


def test_settings_defaults_on_missing_broken_or_unknown(tmp_path):
    assert activation.load_settings(str(tmp_path / "missing.json")) == Settings()
    broken = tmp_path / "broken.json"
    broken.write_text("{ not json", encoding="utf-8")
    assert activation.load_settings(str(broken)) == Settings()
    unknown = tmp_path / "unknown.json"
    unknown.write_text(json.dumps({"mode": "nonsense", "hold_key": "nope", "wake": "bad"}), encoding="utf-8")
    assert activation.load_settings(str(unknown)) == Settings()
    partial = tmp_path / "partial.json"
    partial.write_text(json.dumps({"mode": "always", "hold_key": "nope", "wake": {"es": []}}), encoding="utf-8")
    assert activation.load_settings(str(partial)) == Settings(mode="always")


def test_settings_path_prefers_the_environment_and_the_home_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_SETTINGS", str(tmp_path / "env.json"))
    assert activation.settings_path() == str(tmp_path / "env.json")
    monkeypatch.delenv("FREEFALL_SETTINGS")
    monkeypatch.delenv("CHE_SETTINGS", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert activation.settings_path() == str(tmp_path / "Library/Application Support/Freefall/settings.json")


def test_the_older_settings_variable_still_names_the_file(tmp_path, monkeypatch):
    monkeypatch.delenv("FREEFALL_SETTINGS", raising=False)
    monkeypatch.setenv("CHE_SETTINGS", str(tmp_path / "old.json"))

    assert activation.settings_path() == str(tmp_path / "old.json")


# --------------------------------------------------------------------------- the keys

def test_key_names_are_listed_with_the_default_first():
    names = activation.key_names()
    assert names[0] == "right_option"
    assert set(names) == {"right_option", "right_command", "right_control", "fn", "f5", "f6", "f13"}


def test_key_labels_read_the_pack_language():
    assert activation.key_label("right_option", "es") == "⌥ derecha"
    assert activation.key_label("right_option", "en") == "right ⌥"
    assert activation.key_label("f5", "es") == "F5"
    assert activation.key_label("f5", "en") == "F5"


def key(code, mask=0, on_down=None, on_up=None):
    """A watched key with the callbacks a test can observe."""
    downs, ups = [], []

    def down():
        downs.append(len(downs) + 1)
        if on_down:
            on_down()

    def up():
        ups.append(len(ups) + 1)
        if on_up:
            on_up()

    return HoldKey(code, on_down=down, on_up=up), downs, ups


def test_a_modifier_key_goes_down_and_up_once_per_transition():
    k, downs, ups = key("right_option")
    assert k.keycode == 61 and k.modifier is True
    assert k.held is False and k.chord is False
    k.handle("flags", 61, 0x80000)                 # the option flag is set: down
    assert k.held is True and downs == [1]
    k.handle("flags", 61, 0x80000)                 # the same event again: no new transition
    assert downs == [1]
    k.handle("flags", 61, 0)                       # the flag is gone: up
    assert k.held is False and ups == [1]
    k.handle("flags", 61, 0)                       # a second release changes nothing
    assert ups == [1]


def test_a_modifier_ignores_its_other_kinds_and_other_keycodes():
    k, downs, ups = key("right_option")
    k.handle("down", 61, 0x80000)                  # a modifier never arrives as an ordinary key
    k.handle("flags", 54, 0x100000)                # another modifier changed, not ours
    assert k.held is False and downs == [] and ups == []


def test_an_ordinary_key_repeats_without_calling_down_twice():
    k, downs, ups = key("f5")
    assert k.keycode == 96 and k.modifier is False
    k.handle("down", 96, 0)
    assert k.held is True and downs == [1]
    k.handle("down", 96, 0)                        # key repeat while held
    assert downs == [1]
    k.handle("up", 96, 0)
    assert k.held is False and ups == [1]
    k.handle("up", 96, 0)                          # repeated release
    assert ups == [1]


def test_an_ordinary_key_ignores_flags_and_other_keycodes():
    k, downs, ups = key("f5")
    k.handle("flags", 96, 0)                       # a flags event for an ordinary key says nothing
    k.handle("down", 8, 0)                         # another key, with nothing held
    assert k.held is False and downs == [] and ups == []


def test_a_chord_cancels_the_press_and_resets_on_the_next_one():
    k, _, _ = key("right_option")
    k.handle("flags", 61, 0x80000)                 # the user starts holding to talk
    assert k.chord is False
    k.handle("down", 8, 0x80000)                   # they also pressed "c": a shortcut, not speech
    assert k.chord is True
    k.handle("flags", 61, 0)                       # released
    assert k.held is False and k.chord is True     # the cancel stays for this press
    k.handle("flags", 61, 0x80000)                 # a fresh press
    assert k.held is True and k.chord is False


def test_a_chord_on_an_ordinary_key_cancels_the_press():
    k, _, _ = key("f5")
    k.handle("down", 96, 0)
    k.handle("down", 8, 0)
    assert k.chord is True


def test_events_the_agent_posted_itself_are_ignored():
    k, downs, ups = key("right_option")
    k.handle("flags", 61, 0x80000, ours=True)
    k.handle("down", 8, 0x80000, ours=True)
    assert k.held is False and k.chord is False and downs == [] and ups == []


def test_an_unknown_name_falls_back_to_the_default_key():
    assert HoldKey("not-a-key").name == "right_option"


# --------------------------------------------------------------------------- wake phrases

def test_a_wake_phrase_is_stripped_and_the_command_kept():
    w = Wake()
    assert w.strip("Che, abrí Safari.", "es") == "abrí Safari."
    assert w.strip("hey che open notes", "en") == "open notes"


def test_only_the_wake_phrase_heard_gives_an_empty_command():
    assert Wake().strip("che", "es") == ""
    assert Wake().strip("Che!", "es") == ""


def test_a_sentence_without_the_wake_phrase_is_not_a_command():
    w = Wake()
    assert w.strip("abrí Safari", "es") is None
    assert w.strip("open notes", "en") is None


def test_the_recogniser_spellings_of_the_phrase_work():
    w = Wake()
    assert w.strip("ché abrí Safari", "es") == "abrí Safari"
    assert w.strip("hey chay open notes", "en") == "open notes"


def test_a_phrase_must_end_at_a_word_boundary():
    w = Wake()
    assert w.strip("chequeá el mail", "es") is None
    assert w.strip("computers are great", "en") is None


def test_the_longest_phrase_that_matches_wins():
    w = Wake({"en": ["che", "hey che"]})
    assert w.strip("hey che open notes", "en") == "open notes"
    assert w.strip("che open notes", "en") == "open notes"
    packs = Wake()
    assert packs.strip("hola che andá a mapas", "es") == "andá a mapas"
    assert packs.strip("hey computer play music", "en") == "play music"


def test_a_language_without_phrases_falls_back_to_all_of_them():
    w = Wake({"es": ["che"], "en": ["hey che"]})
    assert w.strip("hey che open notes", "fr") == "open notes"
    assert w.strip("che abrí Safari", "fr") == "abrí Safari"


def test_every_pack_declares_its_wake_phrases():
    w = Wake()
    assert w.strip("che abrí Safari", "es") == "abrí Safari"
    assert w.strip("computer open notes", "en") == "open notes"


# --------------------------------------------------------------------------- the modes

class FakeKey:
    """A HoldKey a test drives by hand: no tap, no thread, and it counts the calls."""

    def __init__(self, start_result=True):
        self.held = False
        self.chord = False
        self.start_result = start_result
        self.started = 0
        self.stopped = 0

    def start(self, timeout=2.0):
        self.started += 1
        return self.start_result

    def stop(self):
        self.stopped += 1


def test_hold_mode_reads_the_key_and_never_the_wake():
    k = FakeKey()
    act = Activation(Settings(mode="hold"), key=k)
    assert act.mode == "hold"
    assert act.open is False and act.cancelled is False
    assert act.start() is True and k.started == 1
    k.held = True
    assert act.open is True
    k.chord = True
    assert act.cancelled is True
    assert act.text("che abrí Safari", "es") == "che abrí Safari"
    act.stop()
    assert k.stopped == 1


def test_hold_mode_reports_a_watcher_that_could_not_start():
    k = FakeKey(start_result=False)
    act = Activation(Settings(mode="hold"), key=k)
    assert act.start() is False and k.started == 1


def test_wake_mode_is_always_open_and_strips_the_phrase():
    k = FakeKey()
    act = Activation(Settings(mode="wake"), key=k)
    assert act.open is True and act.cancelled is False
    assert act.start() is True and k.started == 0
    assert act.text("hey che open notes", "en") == "open notes"
    assert act.text("open notes", "en") is None
    act.stop()
    assert k.stopped == 0


def test_always_mode_passes_the_text_through():
    k = FakeKey()
    act = Activation(Settings(mode="always"), key=k)
    assert act.open is True and act.cancelled is False
    assert act.start() is True and k.started == 0
    assert act.text("che abrí Safari", "es") == "che abrí Safari"
    assert act.text("open notes", "en") == "open notes"
    act.stop()
    assert k.stopped == 0


def test_the_settings_wake_phrases_replace_the_packs():
    act = Activation(Settings(mode="wake", wake={"es": ["ey"]}), key=FakeKey())
    assert act.text("ey abrí Safari", "es") == "abrí Safari"
    assert act.text("che abrí Safari", "es") is None


def test_an_injected_wake_is_used_when_the_settings_have_none():
    act = Activation(Settings(mode="wake"), key=FakeKey(), wake=Wake({"en": ["yo"]}))
    assert act.text("yo open notes", "en") == "open notes"


# --------------------------------------------------------------------------- import cost

def test_importing_activation_does_not_import_quartz():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    code = "import sys, runtime.activation; print('Quartz' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True)
    assert out.stdout.strip() == "False", out.stderr
