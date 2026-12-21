import json
import os
import stat

import pytest

from runtime.appnotes import collect, store
from runtime.appnotes.schema import MAX_APPS, MAX_NOTES_PER_APP, MAX_NOTE_CHARACTERS, AppNote


def test_add_stores_the_note_as_one_plain_line():
    notes = collect.add([], AppNote("", "Mail", "line one\nline two"))

    assert notes == [AppNote("", "Mail", "line one line two")]


def test_an_identical_note_is_kept_once():
    note = AppNote("", "Mail", "sign with 'Best, Sam'")

    assert collect.add(collect.add([], note), note) == [note]


def test_a_note_said_again_becomes_the_last_one():
    first, second = AppNote("com.apple.mail", "Mail", "use dark mode"), AppNote("com.apple.mail", "Mail", "never use it")

    assert collect.add([first, second], first) == [second, first]


def test_an_app_holds_at_most_five_notes():
    notes = []
    for index in range(MAX_NOTES_PER_APP):
        notes = collect.add(notes, AppNote("com.apple.mail", "Mail", f"note {index}"))

    with pytest.raises(ValueError):
        collect.add(notes, AppNote("com.apple.mail", "Mail", "one too many"))


def test_there_are_at_most_ten_apps():
    notes = []
    for index in range(MAX_APPS):
        notes = collect.add(notes, AppNote("", f"App {index}", "hello"))

    with pytest.raises(ValueError):
        collect.add(notes, AppNote("", "App ten", "hello"))


def test_a_note_holds_at_most_two_hundred_characters():
    longest = "x" * MAX_NOTE_CHARACTERS

    notes = collect.add([], AppNote("", "Mail", longest))
    assert notes[0].text == longest

    with pytest.raises(ValueError):
        collect.add([], AppNote("", "Mail", longest + "x"))


@pytest.mark.parametrize(
    "note",
    [AppNote("", "   ", "hello"), AppNote("", "Mail", "   "), AppNote("", "Mail", "```")],
)
def test_an_empty_app_or_text_is_refused(note):
    with pytest.raises(ValueError):
        collect.add([], note)


def test_remove_drops_every_note_of_the_named_app():
    notes = [AppNote("", "Mail", "a"), AppNote("", "Safari", "b"), AppNote("com.apple.mail", "Mail", "c")]

    kept = collect.remove(notes, "Mail")

    assert kept == [AppNote("", "Safari", "b")]


def test_a_missing_file_is_no_notes(tmp_path):
    assert store.load(str(tmp_path / "absent.json")) == []


def test_notes_survive_a_save_and_load(tmp_path):
    path = str(tmp_path / "app-notes.json")
    notes = [AppNote("com.apple.mail", "Mail", "sign with 'Best, Sam'")]

    store.save(notes, path)

    assert store.load(path) == notes


def test_a_write_is_one_owner_only_file_and_no_temporary(tmp_path):
    path = tmp_path / "app-notes.json"

    store.save([AppNote("", "Mail", "hello")], str(path))

    assert [entry.name for entry in tmp_path.iterdir()] == ["app-notes.json"]
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 1
    assert set(document) == {"version", "notes"}


@pytest.mark.skipif(os.name != "posix", reason="file modes are a POSIX idea")
def test_the_file_is_owner_only(tmp_path):
    path = tmp_path / "app-notes.json"

    store.save([AppNote("", "Mail", "hello")], str(path))

    assert stat.S_IMODE(path.stat().st_mode) == store.FILE_MODE


def test_a_corrupt_or_other_version_file_reads_as_empty(tmp_path):
    path = tmp_path / "app-notes.json"
    path.write_text("{ not json", encoding="utf-8")

    assert store.load(str(path)) == []

    path.write_text('{"version": 99, "notes": []}', encoding="utf-8")
    assert store.load(str(path)) == []


def test_a_hand_edited_file_is_cut_to_the_limits(tmp_path):
    path = tmp_path / "app-notes.json"
    entries = [{"bundle_id": "", "app_name": "Mail", "text": f"n{index}"} for index in range(8)]
    path.write_text(json.dumps({"version": 1, "notes": entries}), encoding="utf-8")

    assert store.load(str(path)) == [AppNote("", "Mail", f"n{index}") for index in range(MAX_NOTES_PER_APP)]


def test_a_linked_notes_file_is_refused(tmp_path):
    real = tmp_path / "real.json"
    real.write_text('{"version": 1, "notes": []}', encoding="utf-8")
    link = tmp_path / "app-notes.json"
    link.symlink_to(real)

    with pytest.raises(OSError):
        store.load(str(link))
    with pytest.raises(OSError):
        store.save([], str(link))


def test_an_unsafe_path_is_refused():
    with pytest.raises(OSError):
        store.load("/")


def test_the_path_is_the_environment_then_the_app_support_file(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_APP_NOTES", str(tmp_path / "env.json"))
    assert store.default_path() == str(tmp_path / "env.json")

    monkeypatch.delenv("FREEFALL_APP_NOTES")
    monkeypatch.delenv("CHE_APP_NOTES", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    expected = str(tmp_path / "Library/Application Support/Freefall/app-notes.json")
    assert store.default_path() == expected
