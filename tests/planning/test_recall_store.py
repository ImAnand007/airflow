import json
import os
import stat

import pytest

from runtime.recall import store
from runtime.recall.limits import MAX_FACTS, MAX_FILE_BYTES, MAX_VALUE_CHARACTERS
from runtime.recall.schema import Fact, app_scope, fact_for, global_scope

GLOBAL = global_scope()
MAIL = app_scope("com.apple.mail")


def write_document(path, document):
    path.write_text(json.dumps(document), encoding="utf-8")
    os.chmod(path, 0o600)


def global_entry(key, value):
    return {"scope": "global", "app": "", "key": key, "value": value}


def test_a_missing_file_loads_as_empty_and_is_not_created(tmp_path):
    path = tmp_path / "recall.json"

    assert store.load(str(path)) == []
    assert not path.exists()


def test_facts_survive_a_save_and_load(tmp_path):
    path = str(tmp_path / "recall.json")
    facts = [
        fact_for(GLOBAL, "favorite drink", "flat white"),
        fact_for(MAIL, "sign off", "Best, Sam"),
    ]

    store.save(facts, path)

    assert store.load(path) == facts


def test_unicode_values_survive_a_save_and_load(tmp_path):
    path = str(tmp_path / "recall.json")
    facts = [fact_for(GLOBAL, "saludo", "adiós, ¿cómo estás?")]

    store.save(facts, path)

    assert store.load(path) == facts


def test_save_writes_one_owner_only_file_with_no_temporary_left(tmp_path):
    path = tmp_path / "recall.json"

    store.save([fact_for(GLOBAL, "favorite drink", "flat white")], str(path))

    assert [entry.name for entry in tmp_path.iterdir()] == ["recall.json"]
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document == {
        "version": store.VERSION,
        "facts": [{"scope": "global", "app": "", "key": "favorite drink", "value": "flat white"}],
    }


@pytest.mark.skipif(os.name != "posix", reason="file modes are a POSIX idea")
def test_the_file_is_owner_only(tmp_path):
    path = tmp_path / "recall.json"

    store.save([fact_for(GLOBAL, "favorite drink", "flat white")], str(path))

    assert stat.S_IMODE(path.stat().st_mode) == store.FILE_MODE


def test_default_path_uses_freefall_recall_then_the_app_support_file(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_RECALL", str(tmp_path / "env.json"))
    assert store.default_path() == str(tmp_path / "env.json")

    monkeypatch.delenv("FREEFALL_RECALL")
    monkeypatch.delenv("CHE_RECALL", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert store.default_path() == str(tmp_path / "Library/Application Support/Freefall/recall.json")


def test_the_older_che_recall_variable_is_read_when_the_new_one_is_absent(tmp_path, monkeypatch):
    monkeypatch.delenv("FREEFALL_RECALL", raising=False)
    monkeypatch.setenv("CHE_RECALL", str(tmp_path / "legacy.json"))

    assert store.default_path() == str(tmp_path / "legacy.json")


def test_a_linked_recall_file_is_refused_for_load_and_save(tmp_path):
    real = tmp_path / "real.json"
    write_document(real, {"version": 1, "facts": []})
    link = tmp_path / "recall.json"
    link.symlink_to(real)

    with pytest.raises(OSError):
        store.load(str(link))
    with pytest.raises(OSError):
        store.save([], str(link))
    assert json.loads(real.read_text(encoding="utf-8")) == {"version": 1, "facts": []}


@pytest.mark.skipif(not hasattr(os, "link"), reason="hard links need os.link")
def test_a_hard_linked_recall_file_is_refused_for_load_and_save(tmp_path):
    real = tmp_path / "real.json"
    write_document(real, {"version": 1, "facts": []})
    link = tmp_path / "recall.json"
    os.link(real, link)

    with pytest.raises(OSError):
        store.load(str(link))
    with pytest.raises(OSError):
        store.save([], str(link))


def test_a_directory_or_unsafe_path_is_refused(tmp_path):
    folder = tmp_path / "folder"
    folder.mkdir()

    with pytest.raises(OSError):
        store.load(str(folder))
    with pytest.raises(OSError):
        store.save([], str(folder))
    with pytest.raises(OSError):
        store.load("/")
    with pytest.raises(OSError):
        store.save([], "/")


@pytest.mark.parametrize(
    "text",
    [
        "{ not json",
        "",
        "[]",
        '{"version": 99, "facts": []}',
        '{"version": true, "facts": []}',
        '{"version": 1, "facts": "x"}',
        '{"version": 1, "facts": [{"key": 1}]}',
        '{"version": 1, "facts": [{"scope": "global", "app": "com.apple.mail", "key": "k", "value": "v"}]}',
        '{"version": 1, "facts": [{"scope": "app", "app": "Mail", "key": "k", "value": "v"}]}',
        '{"version": 1, "facts": [{"scope": "elsewhere", "key": "k", "value": "v"}]}',
        '{"version": 1, "facts": [{"scope": "global", "key": "  ", "value": "v"}]}',
        '{"version": 1, "facts": [{"scope": "global", "key": "k", "value": ""}]}',
    ],
)
def test_a_corrupt_file_fails_closed(tmp_path, text):
    path = tmp_path / "recall.json"
    path.write_text(text, encoding="utf-8")
    os.chmod(path, 0o600)

    with pytest.raises(OSError):
        store.load(str(path))


def test_invalid_utf8_fails_closed(tmp_path):
    path = tmp_path / "recall.json"
    path.write_bytes(b"\xff\xfe\x00")
    os.chmod(path, 0o600)

    with pytest.raises(OSError):
        store.load(str(path))


def test_a_corrupt_file_with_a_secret_fails_closed(tmp_path):
    path = tmp_path / "recall.json"
    write_document(path, {"version": 1, "facts": [global_entry("note", "my password is hunter2")]})

    with pytest.raises(OSError):
        store.load(str(path))


def test_a_file_over_the_fact_or_length_limits_fails_closed(tmp_path):
    long_value = tmp_path / "long.json"
    write_document(long_value, {"version": 1, "facts": [global_entry("note", "x" * (MAX_VALUE_CHARACTERS + 1))]})

    with pytest.raises(OSError):
        store.load(str(long_value))

    too_many = tmp_path / "many.json"
    entries = [global_entry(f"note {index}", "value") for index in range(MAX_FACTS + 1)]
    write_document(too_many, {"version": 1, "facts": entries})

    with pytest.raises(OSError):
        store.load(str(too_many))

    too_large = tmp_path / "large.json"
    too_large.write_bytes(b"x" * (MAX_FILE_BYTES + 1))
    os.chmod(too_large, 0o600)

    with pytest.raises(OSError):
        store.load(str(too_large))


def test_a_hand_edited_file_keeps_the_latest_value_and_cleans_fields(tmp_path):
    path = tmp_path / "recall.json"
    entries = [
        {"scope": "global", "key": "Favorite Drink", "value": "tea"},
        {"scope": "global", "app": "", "key": "favorite drink", "value": "coffee"},
        {"scope": "app", "app": "COM.Apple.Mail", "key": "Sign Off", "value": "Best, Sam"},
    ]
    write_document(path, {"version": 1, "facts": entries})

    assert store.load(str(path)) == [
        Fact(GLOBAL, "favorite drink", "coffee"),
        Fact(MAIL, "sign off", "Best, Sam"),
    ]


def test_save_refuses_invalid_facts_and_too_many_facts_without_writing(tmp_path):
    path = tmp_path / "recall.json"

    with pytest.raises(ValueError):
        store.save([Fact(GLOBAL, "note", "my password is hunter2")], str(path))
    with pytest.raises(ValueError):
        store.save([Fact(GLOBAL, "note", "hello"), "not a fact"], str(path))

    facts = [Fact(GLOBAL, f"note {index}", "hello") for index in range(MAX_FACTS + 1)]
    with pytest.raises(ValueError):
        store.save(facts, str(path))

    assert not path.exists()


def test_save_validates_and_deduplicates_facts_latest_wins(tmp_path):
    path = tmp_path / "recall.json"
    facts = [
        Fact(GLOBAL, "Favorite Drink", "tea"),
        Fact(GLOBAL, "favorite drink", "coffee"),
    ]

    store.save(facts, str(path))

    assert store.load(str(path)) == [Fact(GLOBAL, "favorite drink", "coffee")]


@pytest.mark.skipif(os.name != "posix", reason="file modes are a POSIX idea")
def test_an_owner_controlled_folder_without_group_or_world_write_is_accepted(tmp_path):
    folder = tmp_path / "sub"
    folder.mkdir()
    os.chmod(folder, 0o755)
    path = str(folder / "recall.json")
    facts = [fact_for(GLOBAL, "favorite drink", "flat white")]

    store.save(facts, path)

    assert store.load(path) == facts


@pytest.mark.skipif(os.name != "posix", reason="file modes are a POSIX idea")
@pytest.mark.parametrize("mode", [0o775, 0o777])
def test_a_group_or_world_writable_folder_is_refused_without_changing_its_mode(tmp_path, mode):
    folder = tmp_path / "writable"
    folder.mkdir()
    path = folder / "recall.json"
    write_document(path, {"version": store.VERSION, "facts": []})
    os.chmod(folder, mode)

    with pytest.raises(OSError):
        store.load(str(path))
    with pytest.raises(OSError):
        store.save([], str(path))

    assert stat.S_IMODE(folder.stat().st_mode) == mode
    assert json.loads(path.read_text(encoding="utf-8")) == {"version": store.VERSION, "facts": []}
