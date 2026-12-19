"""The menu bar's logic with a fake service: no AppKit, no window, no microphone, no screen.

Only `app.controller` is imported here. The menu bar itself is the thin PyObjC layer that cannot
be exercised without a Mac to look at, so the tests pin down everything it delegates: when the
service is built and stopped, how a restart on a language, engine or activation change works,
what every event kind changes, and what the menu must show in both languages.
"""
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from desktop.application.controller import (
    ACTIVATION_MODES,
    Controller,
    available_languages,
    interface_language,
    system_language,
)

ROOT = Path(__file__).resolve().parent.parent.parent


class FakeService:
    """The `runtime.service.Service` shape: it starts, stops, and says whether it is running."""

    def __init__(self, lang: str = "auto", brain: str = "auto", on_event=None, activation=None):
        self.lang = lang
        self.brain = brain
        self.on_event = on_event
        self.activation = activation
        self.started = 0
        self.stopped = 0
        self._running = False

    def start(self) -> None:
        self.started += 1
        self._running = True

    def stop(self) -> None:
        self.stopped += 1
        self._running = False

    @property
    def running(self) -> bool:
        return self._running


class Factory:
    """Records what the controller asked for, and can refuse to build a service."""

    def __init__(self, fail: bool = False):
        self.calls: list[dict] = []
        self.services: list[FakeService] = []
        self.fail = fail

    def __call__(self, lang: str = "auto", brain: str = "auto", on_event=None, activation=None):
        self.calls.append({"lang": lang, "brain": brain, "on_event": on_event, "activation": activation})
        if self.fail:
            raise RuntimeError("no service")
        service = FakeService(lang, brain, on_event, activation)
        self.services.append(service)
        return service


@dataclass
class FakeSettings:
    """The `runtime.activation.Settings` shape, without importing the runtime."""

    mode: str = "hold"
    hold_key: str = "right_option"
    wake: dict = field(default_factory=dict)


class FakeStore:
    """The controller's `settings_store` shape: settings in memory, no file, no runtime."""

    def __init__(self, mode: str = "hold", hold_key: str = "right_option",
                 keys: tuple = ("right_option", "right_command", "fn", "f5"), labels: dict | None = None):
        self.settings = FakeSettings(mode=mode, hold_key=hold_key)
        self.keys = list(keys)
        self.labels = labels or {}
        self.saved: list = []

    def load(self) -> FakeSettings:
        return self.settings

    def save(self, settings) -> None:
        self.saved.append(settings)
        self.settings = settings

    def key_names(self) -> list[str]:
        return list(self.keys)

    def key_label(self, name: str, lang: str) -> str:
        return self.labels.get((name, lang), name)


def granted() -> dict:
    """A state in which nothing is missing, so a healthy setup shows no permission line."""
    from runtime.permissions import NAMES

    return {name: True for name in NAMES}


class FakePermissions:
    """The controller's `permissions` shape: the state is set here, no system call is ever made."""

    def __init__(self, state: dict | None = None):
        self.state = dict(state) if state is not None else granted()
        self.requested: list[str] = []

    def status(self) -> dict:
        return dict(self.state)

    def request(self, name: str) -> None:
        self.requested.append(name)

    def settings_url(self, name: str) -> str:
        return f"x-apple.systempreferences:test?{name}"


def made(**kwargs):
    factory = Factory()
    kwargs.setdefault("preferred_language", "en")
    kwargs.setdefault("settings_store", FakeStore())
    kwargs.setdefault("permissions", FakePermissions())
    return Controller(factory, **kwargs), factory


def actions(model):
    return [item["action"] for item in model]


def groups(model):
    return [item["group"] for item in model]


# ---------------------------------------------------------------- control
def test_nothing_starts_until_the_user_asks():
    controller, factory = made()
    assert factory.calls == []
    assert controller.running is False
    assert controller.state == "idle"
    assert "toggle" in [item["action"] for item in controller.menu_model()]


def test_the_memory_the_menu_opens_is_the_runtimes_own(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_MEMORY", str(tmp_path / "memory.json"))
    controller, _ = made()

    assert controller.memory_path() == str(tmp_path / "memory.json")


def test_toggle_starts_then_stops_the_service():
    controller, factory = made()
    controller.toggle()
    assert len(factory.calls) == 1
    assert factory.services[0].started == 1
    assert controller.running is True
    assert [item["title"] for item in controller.menu_model() if item["action"] == "toggle"] == ["Stop listening"]

    controller.toggle()
    assert factory.services[0].stopped == 1
    assert controller.running is False
    assert controller.state == "idle"
    assert [item["title"] for item in controller.menu_model() if item["action"] == "toggle"] == ["Start listening"]


def test_start_passes_the_language_the_engine_the_event_hook_and_the_settings():
    controller, factory = made(lang="es", brain="mlx")
    controller.start()
    assert factory.calls == [{"lang": "es", "brain": "mlx", "on_event": controller.handle_event,
                              "activation": controller.settings}]

    factory.calls[0]["on_event"]("state", {"value": "thinking"})
    assert controller.state == "thinking"


def test_starting_twice_keeps_one_service():
    controller, factory = made()
    controller.start()
    controller.start()
    assert len(factory.calls) == 1
    assert factory.services[0].started == 1


def test_stopping_without_a_service_is_a_no_op():
    controller, factory = made()
    controller.stop()
    assert factory.calls == []
    assert controller.running is False


def test_a_language_change_restarts_only_while_running():
    controller, factory = made()
    controller.set_language("es")
    assert controller.lang == "es"
    assert factory.calls == []                       # nothing was running yet

    controller.start()
    controller.set_language("en")
    assert len(factory.calls) == 2
    assert factory.services[0].stopped == 1          # the old service is put down
    assert factory.calls[-1]["lang"] == "en"         # and the new one hears the new language
    assert controller.lang == "en"

    controller.set_language("en")                    # no change, no restart
    assert len(factory.calls) == 2


def test_an_engine_change_restarts_only_while_running():
    controller, factory = made()
    controller.set_brain("mlx")
    assert controller.brain == "mlx"
    assert factory.calls == []

    controller.start()
    controller.set_brain("auto")
    assert len(factory.calls) == 2
    assert factory.calls[-1]["brain"] == "auto"
    assert factory.services[0].stopped == 1


def test_an_unknown_language_or_engine_is_ignored():
    controller, factory = made()
    controller.start()
    controller.set_language("fr")                    # no pack for it
    controller.set_brain("crystal-ball")
    assert controller.lang == "auto"
    assert controller.brain == "auto"
    assert len(factory.calls) == 1                   # neither change restarted anything


def test_a_service_that_will_not_start_is_shown_not_raised():
    controller = Controller(Factory(fail=True), preferred_language="en", settings_store=FakeStore(),
                            permissions=FakePermissions())
    controller.toggle()
    assert controller.running is False
    assert controller.state == "idle"
    assert "no service" in controller.last_error
    error_line = [item for item in controller.menu_model() if item["group"] == "error"]
    assert error_line and "no service" in error_line[0]["title"]


# ----------------------------------------------------------------- events
def test_every_event_kind_updates_what_the_controller_keeps():
    controller, factory = made()
    controller.start()
    hook = factory.calls[0]["on_event"]

    hook("state", {"value": "acting"})
    assert controller.state == "acting"

    hook("transcript", {"text": "abrí las notas", "lang": "es"})
    assert controller.last_transcript == "abrí las notas"
    assert controller.last_transcript_lang == "es"

    hook("action", {"line": 'open_app "Notes"', "status": "done"})
    assert controller.last_action == 'open_app "Notes"'
    assert controller.last_action_status == "done"

    hook("error", {"message": "microphone is busy"})
    assert controller.last_error == "microphone is busy"


def test_unknown_kinds_and_unusable_data_are_ignored():
    controller, factory = made()
    controller.start()
    hook = factory.calls[0]["on_event"]

    hook("state", {"value": "dancing"})              # not one of the four states
    assert controller.state == "listening"           # start() put it there, and it stays
    hook("state", "not a dict")
    hook("transcript", {"text": 5})
    hook("action", {"line": None})
    hook("error", {"message": ""})
    hook("sing", {"text": "la la"})
    assert controller.last_transcript == ""
    assert controller.last_action == ""
    assert controller.last_error == ""
    assert controller.state == "listening"


# ------------------------------------------------------------------- menu
def test_the_menu_model_has_every_control_in_order():
    controller, _ = made()
    model = controller.menu_model()
    assert [item["group"] for item in model[:3]] == ["status", "toggle", "heard"]
    assert groups(model)[-2:] == ["memory", "quit"]
    assert {"toggle", "open_memory", "quit"} <= set(actions(model))
    for item in model:
        assert set(item) == {"title", "enabled", "checked", "action", "group"}
        assert isinstance(item["title"], str) and item["title"]
        assert isinstance(item["enabled"], bool)
        assert isinstance(item["checked"], bool)
    # The status and the last-heard lines are information only: nothing to click.
    assert all(item["action"] is None for item in model if item["group"] in ("status", "heard"))


def test_the_language_choices_are_the_installed_packs_plus_auto():
    from runtime import lang as L

    controller, _ = made()
    choices = [item["action"] for item in controller.menu_model() if item["group"] == "language"]
    assert choices == [f"set_language:{code}" for code in available_languages()]
    assert choices[0] == "set_language:auto"
    for code in L.available():
        assert f"set_language:{code}" in choices


def test_the_menu_checks_the_current_language_and_engine():
    controller, _ = made()
    checked = {item["action"]: item["checked"] for item in controller.menu_model()}
    assert checked["set_language:auto"] is True
    assert checked["set_language:es"] is False
    assert checked["set_brain:auto"] is True
    assert checked["set_brain:mlx"] is False

    controller, _ = made(lang="es", brain="mlx")
    checked = {item["action"]: item["checked"] for item in controller.menu_model()}
    assert checked["set_language:es"] is True
    assert checked["set_language:auto"] is False
    assert checked["set_brain:mlx"] is True


def test_the_menu_is_written_in_the_interface_language():
    english, _ = made(preferred_language="en")
    spanish, _ = made(preferred_language="es-AR")
    assert english.interface_lang == "en"
    assert spanish.interface_lang == "es"

    def title(controller, key):
        return [item["title"] for item in controller.menu_model() if item["action"] == key][0]

    assert title(english, "quit") == "Quit Freefall"
    assert title(spanish, "quit") == "Salí de Freefall"
    assert title(english, "toggle") == "Start listening"
    assert title(spanish, "toggle") == "Empezá a escuchar"
    assert english.menu_model()[0]["title"] == "Not listening"
    assert spanish.menu_model()[0]["title"] == "Sin escuchar"


def test_the_status_line_and_the_glyph_follow_the_state():
    # In "always" mode the waiting line is the plain listening word, so this pins the state
    # machine alone; the activation wording has its own test below.
    controller, factory = made(settings_store=FakeStore(mode="always"))
    controller.start()
    hook = factory.calls[0]["on_event"]
    for value, glyph in (("listening", "●"), ("thinking", "◐"), ("acting", "▶")):
        hook("state", {"value": value})
        assert controller.glyph == glyph
        assert controller.menu_model()[0]["title"] == value.capitalize()

    controller.stop()
    assert controller.glyph == "○"
    assert controller.menu_model()[0]["title"] == "Not listening"
    hook("state", {"value": "acting"})               # a late event cannot wake the menu
    assert controller.glyph == "○"


def test_the_last_heard_and_the_error_show_up_in_the_menu():
    controller, factory = made()
    model = controller.menu_model()
    assert [item["title"] for item in model if item["group"] == "heard"] == ["Nothing heard yet"]

    controller.start()
    hook = factory.calls[0]["on_event"]
    hook("transcript", {"text": "abrí el calendario", "lang": "es"})
    hook("error", {"message": "no microphone"})
    model = controller.menu_model()
    assert "abrí el calendario" in [item["title"] for item in model if item["group"] == "heard"][0]
    assert [item["title"] for item in model if item["group"] == "error"] == ["Error: no microphone"]


# --------------------------------------------------------------- activation
def activation_items(controller):
    return [item for item in controller.menu_model() if item["group"] == "activation"]


def test_the_settings_are_loaded_when_the_controller_is_created():
    store = FakeStore(mode="wake", hold_key="f5")
    controller = Controller(Factory(), preferred_language="en", settings_store=store,
                            permissions=FakePermissions())
    assert controller.settings is store.settings
    assert controller.settings.mode == "wake"
    assert controller.settings.hold_key == "f5"


def test_the_activation_mode_is_saved_and_restarts_only_while_running():
    store = FakeStore(mode="hold")
    controller, factory = made(settings_store=store)

    controller.set_activation("wake")
    assert controller.settings.mode == "wake"
    assert store.saved == [store.settings]           # written through the store
    assert factory.calls == []                       # nothing was running yet

    controller.start()
    controller.set_activation("always")
    assert len(factory.calls) == 2
    assert factory.services[0].stopped == 1          # the old service is put down
    assert factory.calls[-1]["activation"].mode == "always"
    assert controller.settings.mode == "always"

    controller.set_activation("always")              # no change, no restart
    assert len(factory.calls) == 2


def test_an_unknown_activation_mode_is_ignored():
    controller, factory = made()
    controller.start()
    controller.set_activation("telepathy")
    assert controller.settings.mode == "hold"
    assert len(factory.calls) == 1                   # nothing restarted


def test_the_hold_key_is_saved_and_restarts_only_while_running():
    store = FakeStore(mode="hold", hold_key="right_option")
    controller, factory = made(settings_store=store)

    controller.set_hold_key("f5")
    assert controller.settings.hold_key == "f5"
    assert store.saved == [store.settings]
    assert factory.calls == []

    controller.start()
    controller.set_hold_key("fn")
    assert len(factory.calls) == 2
    assert factory.services[0].stopped == 1
    assert factory.calls[-1]["activation"].hold_key == "fn"

    controller.set_hold_key("fn")                    # no change, no restart
    assert len(factory.calls) == 2


def test_an_unknown_hold_key_is_ignored():
    controller, factory = made(settings_store=FakeStore(keys=("right_option", "f5")))
    controller.start()
    controller.set_hold_key("caps_lock")
    assert controller.settings.hold_key == "right_option"
    assert len(factory.calls) == 1


def test_the_factory_receives_the_current_settings():
    store = FakeStore(mode="wake", hold_key="f5")
    controller, factory = made(settings_store=store)
    controller.start()
    assert factory.calls[0]["activation"] is controller.settings
    assert factory.calls[0]["activation"].mode == "wake"


def test_the_activation_group_sits_between_the_language_and_the_engine():
    controller, _ = made()
    blocks = [item["group"] for item in controller.menu_model()]
    assert blocks.index("activation") > max(i for i, g in enumerate(blocks) if g == "language")
    assert blocks.index("activation") < min(i for i, g in enumerate(blocks) if g == "engine")


def test_the_activation_choices_are_in_both_languages_with_the_current_one_checked():
    english, _ = made(preferred_language="en", settings_store=FakeStore(mode="wake"))
    spanish, _ = made(preferred_language="es", settings_store=FakeStore(mode="wake"))

    en = activation_items(english)
    assert [item["action"] for item in en] == [f"set_activation:{mode}" for mode in ACTIVATION_MODES]
    assert [item["title"] for item in en] == ["Hold a key to talk", "Wake phrase", "Always listening"]
    assert [item["checked"] for item in en] == [mode == "wake" for mode in ACTIVATION_MODES]

    es = activation_items(spanish)
    assert [item["title"] for item in es] == ["Mantener una tecla para hablar",
                                              "Frase de activación", "Escucha continua"]


def test_the_key_lines_are_only_in_hold_mode_and_use_the_language_label():
    labels = {("right_option", "en"): "⌥ right", ("right_option", "es"): "⌥ derecha",
              ("f5", "en"): "F5", ("f5", "es"): "F5"}
    store = FakeStore(mode="hold", hold_key="right_option", keys=("right_option", "f5"), labels=labels)

    english, _ = made(preferred_language="en", settings_store=store)
    keys = [item for item in activation_items(english) if item["action"].startswith("set_hold_key:")]
    assert [item["action"] for item in keys] == ["set_hold_key:right_option", "set_hold_key:f5"]
    assert [item["title"] for item in keys] == ["  ⌥ right", "  F5"]   # indented, in the interface language
    assert [item["checked"] for item in keys] == [True, False]

    spanish, _ = made(preferred_language="es", settings_store=store)
    keys = [item for item in activation_items(spanish) if item["action"].startswith("set_hold_key:")]
    assert keys[0]["title"] == "  ⌥ derecha"

    for mode in ("wake", "always"):
        other, _ = made(settings_store=FakeStore(mode=mode, keys=("right_option",)))
        assert not [item for item in activation_items(other) if item["action"].startswith("set_hold_key:")]


def test_the_status_line_says_how_to_talk():
    labels = {("right_option", "en"): "⌥ right", ("right_option", "es"): "⌥ derecha"}

    hold, _ = made(preferred_language="en", settings_store=FakeStore(mode="hold", labels=labels))
    assert hold.menu_model()[0]["title"] == "Not listening"          # stopped: nothing to hold yet
    hold.start()
    assert hold.menu_model()[0]["title"] == "Hold ⌥ right and speak"

    wake, _ = made(preferred_language="en", settings_store=FakeStore(mode="wake"))
    wake.start()
    assert wake.menu_model()[0]["title"] == "Say «Hey Freefall» and what you need"

    always, _ = made(preferred_language="en", settings_store=FakeStore(mode="always"))
    always.start()
    assert always.menu_model()[0]["title"] == "Listening"

    spanish, _ = made(preferred_language="es", settings_store=FakeStore(mode="hold", labels=labels))
    spanish.start()
    assert spanish.menu_model()[0]["title"] == "Mantené ⌥ derecha y hablá"

    spanish_wake, _ = made(preferred_language="es", settings_store=FakeStore(mode="wake"))
    spanish_wake.start()
    assert spanish_wake.menu_model()[0]["title"] == "Decí «Hola Freefall» y lo que necesitás"


def test_the_status_line_is_a_hint_between_commands_but_not_while_busy():
    controller, factory = made(settings_store=FakeStore(mode="hold",
                                                        labels={("right_option", "en"): "⌥ right"}))
    controller.start()
    hook = factory.calls[0]["on_event"]

    hook("state", {"value": "idle"})                 # resting between commands
    assert controller.menu_model()[0]["title"] == "Hold ⌥ right and speak"

    hook("state", {"value": "thinking"})             # a command is being decided
    assert controller.menu_model()[0]["title"] == "Thinking"

    hook("state", {"value": "acting"})
    assert controller.menu_model()[0]["title"] == "Acting"


def test_the_fallback_store_is_used_when_the_activation_module_is_missing(monkeypatch):
    # Block the import however the module happens to be reachable: the sys.modules entry covers
    # a module that exists, and the attribute covers one another test already imported.
    import runtime

    monkeypatch.setitem(sys.modules, "runtime.activation", None)
    monkeypatch.delattr(runtime, "activation", raising=False)
    controller = Controller(Factory(), preferred_language="en", permissions=FakePermissions())

    assert controller.settings.mode == "always"      # nothing to hold without the runtime
    assert controller.settings.hold_key == ""

    model = controller.menu_model()
    checked = {item["action"]: item["checked"] for item in model if item["group"] == "activation"}
    assert checked == {"set_activation:hold": False, "set_activation:wake": False,
                       "set_activation:always": True}
    assert not [item for item in model if item["action"] and item["action"].startswith("set_hold_key:")]


# -------------------------------------------------------------- permissions
def permission_items(controller):
    return [item for item in controller.menu_model() if item["group"] == "permissions"]


def test_a_healthy_setup_shows_no_permission_lines():
    controller, _ = made()
    assert permission_items(controller) == []
    assert controller.menu_model()[0]["title"] == "Not listening"
    toggle = [item for item in controller.menu_model() if item["action"] == "toggle"]
    assert [item["enabled"] for item in toggle] == [True]


def test_missing_permissions_are_lines_and_unknown_ones_are_hidden():
    state = {"accessibility": False, "input_monitoring": False,
             "microphone": None, "screen_recording": True}
    english, _ = made(preferred_language="en", permissions=FakePermissions(state))
    spanish, _ = made(preferred_language="es", permissions=FakePermissions(state))

    en = permission_items(english)
    assert [item["action"] for item in en] == ["grant:accessibility", "grant:input_monitoring"]
    assert [item["title"] for item in en] == ["Grant: Accessibility", "Grant: Input Monitoring"]
    assert all(item["enabled"] for item in en)

    es = permission_items(spanish)
    assert [item["action"] for item in es] == ["grant:accessibility", "grant:input_monitoring"]
    assert [item["title"] for item in es] == ["Dar permiso: Accesibilidad",
                                              "Dar permiso: Monitorización de entrada"]


def test_the_permissions_group_sits_first_after_the_status_line():
    controller, _ = made(permissions=FakePermissions({"accessibility": False, "microphone": False}))
    groups = [item["group"] for item in controller.menu_model()]
    assert groups[0] == "status"
    assert groups[1:3] == ["permissions", "permissions"]
    assert groups[3:5] == ["toggle", "heard"]


def test_a_missing_accessibility_disables_start_and_the_status_says_so():
    english, _ = made(preferred_language="en", permissions=FakePermissions({"accessibility": False}))
    spanish, _ = made(preferred_language="es", permissions=FakePermissions({"accessibility": False}))

    assert english.menu_model()[0]["title"] == "Needs permissions"
    assert [item["enabled"] for item in english.menu_model() if item["action"] == "toggle"] == [False]
    assert spanish.menu_model()[0]["title"] == "Faltan permisos"

    healthy, _ = made()
    assert healthy.menu_model()[0]["title"] == "Not listening"
    assert [item["enabled"] for item in healthy.menu_model() if item["action"] == "toggle"] == [True]


def test_refresh_permissions_re_reads_the_state_without_a_restart():
    perms = FakePermissions({"accessibility": False})
    controller, _ = made(permissions=perms)
    assert [item["action"] for item in permission_items(controller)] == ["grant:accessibility"]

    perms.state = {"accessibility": True}             # granted in System Settings
    controller.refresh_permissions()
    assert permission_items(controller) == []
    assert controller.menu_model()[0]["title"] == "Not listening"


def test_grant_asks_macos_and_returns_the_settings_pane():
    perms = FakePermissions({"microphone": False})
    controller, _ = made(permissions=perms)
    url = controller.grant("microphone")
    assert perms.requested == ["microphone"]
    assert url == "x-apple.systempreferences:test?microphone"


def test_a_broken_permissions_source_never_stops_the_menu():
    class Broken:
        def status(self):
            raise RuntimeError("no")

        def request(self, name):
            raise RuntimeError("no")

        def settings_url(self, name):
            raise RuntimeError("no")

    controller, _ = made(permissions=Broken())
    assert permission_items(controller) == []         # drawing never raises
    assert controller.menu_model()[0]["title"] == "Not listening"
    assert controller.grant("accessibility") == ""


# ------------------------------------------------------- interface language
@pytest.mark.parametrize("tag,expected", [
    ("es-AR", "es"), ("es_AR.UTF-8", "es"), ("en_US", "en"), ("fr-FR", "en"), (None, "en"),
])
def test_the_interface_language_is_the_system_language_or_english(tag, expected):
    assert interface_language(tag) == expected


def test_the_system_language_reads_the_locale_environment(monkeypatch):
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(var, raising=False)
    assert system_language() is None
    monkeypatch.setenv("LANG", "es_AR.UTF-8")
    assert system_language() == "es"
    monkeypatch.setenv("LC_MESSAGES", "en_US.UTF-8")   # the most specific variable wins
    assert system_language() == "en"


# ------------------------------------------------------------- no AppKit
def test_importing_the_controller_does_not_import_appkit():
    code = (
        "import sys, desktop.application.controller, runtime.permissions;"
        "assert 'AppKit' not in sys.modules;"
        "assert 'Quartz' not in sys.modules;"
        "assert 'objc' not in sys.modules;"
        "assert 'desktop.application.menubar' not in sys.modules;"
        "assert 'runtime.service' not in sys.modules;"
        "assert 'runtime.activation' not in sys.modules"      # the settings store is imported on use
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT),
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
