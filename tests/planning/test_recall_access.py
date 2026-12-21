from __future__ import annotations

import threading

import pytest

from runtime import memory
from runtime.recall import access, store, transaction
from runtime.recall.schema import fact_for, global_scope

LINE = 'open_url "https://calendar.google.com"'


def test_local_user_is_trusted_by_default() -> None:
    assert access.trusted() is True


def test_an_untrusted_context_is_reset_on_exit() -> None:
    with access.untrusted():
        assert access.trusted() is False

    assert access.trusted() is True


def test_an_untrusted_context_resets_after_an_exception() -> None:
    with pytest.raises(RuntimeError):
        with access.untrusted():
            assert access.trusted() is False
            raise RuntimeError("boom")

    assert access.trusted() is True


def test_nested_untrusted_contexts_keep_the_outer_context() -> None:
    with access.untrusted():
        with access.untrusted():
            assert access.trusted() is False

        assert access.trusted() is False

    assert access.trusted() is True


def test_a_new_thread_starts_trusted_inside_an_untrusted_context() -> None:
    seen: list[bool] = []

    def inspect() -> None:
        seen.append(access.trusted())

    with access.untrusted():
        worker = threading.Thread(target=inspect)
        worker.start()
        worker.join()

    assert seen == [True]


def test_untrusted_callers_cannot_remember_recall_facts(tmp_path) -> None:
    path = str(tmp_path / "recall.json")
    original = fact_for(global_scope(), "favorite drink", "flat white")
    transaction.remember(original, path)

    with access.untrusted():
        with pytest.raises(PermissionError):
            transaction.remember(fact_for(global_scope(), "note", "hello"), path)

    assert store.load(path) == [original]


def test_untrusted_callers_cannot_forget_recall_facts(tmp_path) -> None:
    path = str(tmp_path / "recall.json")
    original = fact_for(global_scope(), "favorite drink", "flat white")
    transaction.remember(original, path)

    with access.untrusted():
        with pytest.raises(PermissionError):
            transaction.forget(global_scope(), "favorite drink", path)

    assert store.load(path) == [original]


def test_untrusted_callers_cannot_clear_recall_facts(tmp_path) -> None:
    path = str(tmp_path / "recall.json")
    original = fact_for(global_scope(), "favorite drink", "flat white")
    transaction.remember(original, path)

    with access.untrusted():
        with pytest.raises(PermissionError):
            transaction.clear(path=path)

    assert store.load(path) == [original]


def test_untrusted_callers_cannot_save_the_recall_file_directly(tmp_path) -> None:
    path = tmp_path / "recall.json"
    fact = fact_for(global_scope(), "favorite drink", "flat white")

    with access.untrusted():
        with pytest.raises(PermissionError):
            store.save([fact], str(path))

    assert not path.exists()


def test_untrusted_callers_cannot_write_legacy_memory_aliases(tmp_path) -> None:
    path = tmp_path / "memory.json"
    aliases = memory.Memory(str(path))
    aliases.learn("calendario", "es", LINE)
    before = path.read_text(encoding="utf-8")
    resolved: list[tuple[str, str]] = []

    def resolver(words: str, language: str) -> str:
        resolved.append((words, language))
        return LINE

    with access.untrusted():
        with pytest.raises(PermissionError):
            aliases.learn("notas", "es", 'open_app "Notes"')
        with pytest.raises(PermissionError):
            aliases.forget("calendario", "es")
        with pytest.raises(PermissionError):
            aliases.note_use("calendario", "es")
        with pytest.raises(PermissionError):
            aliases.teach("cuando digo notas abrí Notes", "es", resolver)

        assert aliases.resolve("calendario", "es") == LINE
        assert aliases.items("es") == [("calendario", LINE)]

    assert resolved == []
    assert path.read_text(encoding="utf-8") == before
