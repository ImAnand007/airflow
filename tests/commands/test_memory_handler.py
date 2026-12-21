from __future__ import annotations

import os

from runtime.executor import DONE
from runtime.recall import store, transaction
from runtime.recall.schema import fact_for, global_scope
from runtime.recollection import Command, CommandKind, handler, reply
from runtime.recollection.handler import MemoryConditions, MemoryOutcome
from tests.support.memory_commands import (
    ASK,
    CLEAR,
    FORGET,
    REMEMBER,
    clean_preferences as clean_preferences,
    recall_file as recall_file,
)


def _handle_memory(text: str, recall_file: str, *, is_trusted: bool = True) -> MemoryOutcome:
    return handler.handle(text, "en", MemoryConditions(), path=recall_file,
                          is_trusted=lambda: is_trusted)


def test_untrusted_access_never_mutates_memory(recall_file) -> None:
    outcome = _handle_memory(REMEMBER, recall_file, is_trusted=False)

    assert outcome.handled and outcome.answer == handler.message("en", "refused")
    assert not outcome.changed and store.load(recall_file) == []


def test_forget_reports_a_missing_key_and_only_counts_a_real_change(recall_file) -> None:
    missing = _handle_memory(FORGET, recall_file)
    assert missing.handled and not missing.changed and missing.status == DONE
    assert missing.answer == handler.message("en", "missing", key="project name")
    assert not os.path.exists(recall_file)

    transaction.remember(fact_for(global_scope(), "project name", "maple"), recall_file)
    present = _handle_memory(FORGET, recall_file)
    assert present.changed and present.status == DONE
    assert present.answer == reply(Command(CommandKind.FORGET, "project name"), "en")
    assert store.load(recall_file) == []


def test_clear_only_counts_a_real_change(recall_file) -> None:
    empty = _handle_memory(CLEAR, recall_file)
    assert empty.handled and not empty.changed and empty.status == DONE
    assert empty.answer == reply(Command(CommandKind.CLEAR), "en")
    assert not os.path.exists(recall_file)

    transaction.remember(fact_for(global_scope(), "project name", "maple"), recall_file)
    present = _handle_memory(CLEAR, recall_file)
    assert present.changed and present.status == DONE
    assert store.load(recall_file) == []

    again = _handle_memory(CLEAR, recall_file)
    assert again.handled and not again.changed and again.status == DONE


def test_ask_surfaces_an_unreadable_file_as_unavailable(recall_file) -> None:
    with open(recall_file, "w", encoding="utf-8") as file:
        file.write("not json")
    os.chmod(recall_file, 0o600)

    outcome = _handle_memory(ASK, recall_file)

    assert outcome.handled and not outcome.changed
    assert outcome.answer == handler.message("en", "unavailable")
