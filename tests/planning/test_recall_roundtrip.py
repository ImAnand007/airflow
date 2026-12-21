import json
import os

import pytest

from runtime.recall import clean, records, store
from runtime.recall.enums import ScopeKind
from runtime.recall.schema import Fact, Scope, fact_for, global_scope

GLOBAL = global_scope()
MARKED_TEXTS = [
    ("> # title", "title"),
    ("> > # title", "title"),
    ("# > title", "title"),
    ("system: > # title", "title"),
    ("##\ntitle", "title"),
    ("system\n: hello", "hello"),
    ("<\nsystem> hello", "hello"),
]


def write_document(path, document):
    path.write_text(json.dumps(document), encoding="utf-8")
    os.chmod(path, 0o600)


@pytest.mark.parametrize("app", [0, None, [], {}, 1, False])
def test_a_global_scope_rejects_non_text_app_values(app):
    with pytest.raises(ValueError):
        Scope(ScopeKind.GLOBAL, app)


def test_a_global_scope_accepts_only_empty_text_app():
    assert Scope(ScopeKind.GLOBAL, "") == GLOBAL
    with pytest.raises(ValueError):
        Scope(ScopeKind.GLOBAL, "com.apple.mail")


@pytest.mark.parametrize("text, expected", MARKED_TEXTS)
def test_marker_cleaning_is_idempotent(text, expected):
    once = clean.field_line(text)

    assert once == expected
    assert clean.field_line(once) == once


def test_save_normalizes_marked_fields_and_reload_is_stable(tmp_path):
    path = tmp_path / "recall.json"

    store.save([Fact(GLOBAL, "> # Favorite Drink", "> # title")], str(path))

    loaded = store.load(str(path))
    assert loaded == [Fact(GLOBAL, "favorite drink", "title")]
    store.save(loaded, str(path))
    assert store.load(str(path)) == loaded


def test_loading_marked_fields_cleans_them_to_a_fixed_point(tmp_path):
    path = tmp_path / "recall.json"
    write_document(path, {"version": 1, "facts": [
        {"scope": "global", "app": "", "key": "> # Favorite Drink", "value": "> > # title"},
    ]})

    loaded = store.load(str(path))

    assert loaded == [Fact(GLOBAL, "favorite drink", "title")]
    store.save(loaded, str(path))
    assert store.load(str(path)) == loaded


@pytest.mark.parametrize("app", [None, 0, [], "com.apple.mail"])
def test_loading_a_global_fact_rejects_non_text_or_named_app(tmp_path, app):
    path = tmp_path / "recall.json"
    write_document(path, {"version": 1, "facts": [
        {"scope": "global", "app": app, "key": "note", "value": "hello"},
    ]})

    with pytest.raises(OSError):
        store.load(str(path))


def test_encode_normalizes_and_guards_facts_at_write():
    encoded = records.encode([Fact(GLOBAL, "> # Favorite Drink", "##\ntitle")])

    assert encoded == {
        "version": records.VERSION,
        "facts": [{"scope": "global", "app": "", "key": "favorite drink", "value": "title"}],
    }
    with pytest.raises(ValueError):
        records.encode([Fact(GLOBAL, "note", "> # my password is hunter2")])


@pytest.mark.parametrize(
    "key, value",
    [
        ("note", "> # my password is hunter2"),
        ("> > # my password is hunter2", "value"),
    ],
)
def test_write_and_load_both_guard_nested_marker_secrets(tmp_path, key, value):
    path = tmp_path / "recall.json"

    with pytest.raises(ValueError):
        fact_for(GLOBAL, key, value)
    with pytest.raises(ValueError):
        store.save([Fact(GLOBAL, key, value)], str(path))
    assert not path.exists()

    write_document(path, {"version": 1, "facts": [
        {"scope": "global", "app": "", "key": key, "value": value},
    ]})
    with pytest.raises(OSError):
        store.load(str(path))
