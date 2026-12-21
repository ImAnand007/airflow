import json
import os

import pytest

from runtime.recall import store
from runtime.recall.limits import (
    MAX_APP_CHARACTERS,
    MAX_FACTS,
    MAX_KEY_CHARACTERS,
    MAX_VALUE_CHARACTERS,
)
from runtime.recall.schema import Fact, app_scope, fact_for, global_scope

GLOBAL = global_scope()


def write_document(path, document):
    path.write_text(json.dumps(document), encoding="utf-8")
    os.chmod(path, 0o600)


@pytest.mark.parametrize(
    "key, value",
    [
        ("password", "hunter2"),
        ("passphrase", "hunter2"),
        ("token", "abc123"),
        ("access token", "abc123"),
        ("парола", "abc123"),
        ("passwort", "geheim"),
    ],
)
def test_fields_that_together_announce_a_secret_are_refused(key, value):
    with pytest.raises(ValueError):
        fact_for(GLOBAL, key, value)


@pytest.mark.parametrize(
    "value",
    [
        "https://user:password@example.com",
        "https://user@example.com",
        "go to https://user:password@example.com/profile now",
        "//user:password@example.com/path",
    ],
)
def test_a_url_with_userinfo_is_refused(value):
    with pytest.raises(ValueError):
        fact_for(GLOBAL, "note", value)


def test_an_at_sign_outside_the_url_authority_is_allowed():
    fact = fact_for(GLOBAL, "note", "https://example.com/profile?email=a@b.example")

    assert fact.value == "https://example.com/profile?email=a@b.example"


@pytest.mark.parametrize("key, value", [("{me.password}", "hello"), ("note", "{secret.1}")])
def test_placeholders_are_refused(key, value):
    with pytest.raises(ValueError):
        fact_for(GLOBAL, key, value)


def test_invalid_unicode_is_refused_before_cleaning_or_writing(tmp_path):
    path = tmp_path / "recall.json"

    with pytest.raises(ValueError):
        fact_for(GLOBAL, "note", "bad \ud800 text")
    with pytest.raises(ValueError):
        store.save([Fact(GLOBAL, "note", "bad \ud800 text")], str(path))
    assert not path.exists()


def test_bidi_format_controls_are_removed_from_stored_text():
    fact = fact_for(GLOBAL, "note", "safe\u202etext\u200b")

    assert fact.value == "safe text"


def test_a_normalized_key_that_expands_past_the_limit_is_refused():
    with pytest.raises(ValueError):
        fact_for(GLOBAL, "\ufdfa" * MAX_KEY_CHARACTERS, "hello")


def test_save_refuses_a_document_that_load_would_reject_as_too_large(tmp_path):
    path = tmp_path / "recall.json"
    app = app_scope("a" * 63 + "." + "a" * 63 + "." + "a" * 63 + "." + "a" * (MAX_APP_CHARACTERS - 194))
    facts = [
        Fact(app, "\U00010428" * 77 + f"{index:03d}", "😀" * MAX_VALUE_CHARACTERS)
        for index in range(MAX_FACTS)
    ]

    with pytest.raises(ValueError):
        store.save(facts, str(path))
    assert not path.exists()


def test_corrupt_documents_with_unknown_fields_fail_closed(tmp_path):
    path = tmp_path / "recall.json"
    for document in (
        {"version": 1, "facts": [], "extra": True},
        {"version": 1, "facts": [{"scope": "global", "app": "", "key": "k", "value": "v", "extra": True}]},
    ):
        write_document(path, document)

        with pytest.raises(OSError):
            store.load(str(path))


def test_corrupt_documents_with_duplicate_keys_fail_closed(tmp_path):
    path = tmp_path / "recall.json"
    path.write_text(
        '{"version": 1, "version": 1, "facts": [{"scope": "global", "key": "k", "value": "v"}]}',
        encoding="utf-8",
    )
    os.chmod(path, 0o600)

    with pytest.raises(OSError):
        store.load(str(path))


def test_a_corrupt_document_with_a_surrogate_fails_closed(tmp_path):
    path = tmp_path / "recall.json"
    path.write_text(
        '{"version": 1, "facts": [{"scope": "global", "key": "k", "value": "bad \\ud800"}]}',
        encoding="utf-8",
    )
    os.chmod(path, 0o600)

    with pytest.raises(OSError):
        store.load(str(path))


@pytest.mark.skipif(os.name != "posix", reason="directory links are a POSIX idea")
def test_a_linked_recall_directory_is_refused_for_load_and_save(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "linked"
    link.symlink_to(real, target_is_directory=True)
    target = str(link / "recall.json")

    with pytest.raises(OSError):
        store.load(target)
    with pytest.raises(OSError):
        store.save([fact_for(GLOBAL, "note", "hello")], target)
    assert list(real.iterdir()) == []
