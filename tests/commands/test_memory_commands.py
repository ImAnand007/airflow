from __future__ import annotations

import pytest

from runtime.fast import READY
from runtime.recall import store, transaction
from runtime.recall.schema import app_scope, fact_for, global_scope
from runtime.recollection import Command, CommandKind, handler, reply
from runtime.recollection.handler import MemoryConditions
from tests.support.live_fakes import screen as screen
from tests.support.memory_commands import (
    ASK,
    CLEAR,
    EDIT,
    FORGET,
    NOTES,
    REMEMBER,
    build as build,
    clean_preferences as clean_preferences,
    recall_file as recall_file,
)


def test_a_final_voice_remember_stores_a_global_fact_and_answers_locally(build, recall_file) -> None:
    live, executor = build({REMEMBER: [(0, "open", READY, NOTES, "open notes")]})

    report = live.finish(REMEMBER, "en")

    assert [fact.key for fact in store.load(recall_file)] == ["project name"]
    assert store.load(recall_file)[0].value == "maple"
    assert report.answer == reply(Command(CommandKind.REMEMBER, "project name", "maple"), "en")
    assert executor.ran == [] and live.last_run is None and live.recent is not None


def test_a_final_voice_ask_reads_the_fact_and_reports_an_unknown_key(build, recall_file) -> None:
    transaction.remember(fact_for(global_scope(), "project name", "maple"), recall_file)
    live, _ = build()

    found = live.finish(ASK, "en")
    missing = live.finish("what is the value of my favorite drink", "en")

    assert "maple" in found.answer
    assert missing.answer == reply(Command(CommandKind.ASK, "favorite drink"), "en")
    assert [fact.key for fact in store.load(recall_file)] == ["project name"]


def test_edit_forget_and_clear_change_only_global_facts(build, recall_file) -> None:
    global_fact = fact_for(global_scope(), "project name", "maple")
    app_fact = fact_for(app_scope("com.apple.Notes"), "project name", "cedar")
    transaction.remember(global_fact, recall_file)
    transaction.remember(app_fact, recall_file)
    live, _ = build()

    live.finish(EDIT, "en")
    assert next(fact.value for fact in store.load(recall_file) if fact.scope == global_scope()) == "oak"

    live.finish(FORGET, "en")
    assert store.load(recall_file) == [app_fact]

    transaction.remember(global_fact, recall_file)
    live.finish(CLEAR, "en")
    assert store.load(recall_file) == [app_fact]


@pytest.mark.parametrize(("text", "line"), [
    ("open notes", NOTES),
    ("clear everything", "key cmd+delete"),
])
def test_an_ordinary_command_is_never_hijacked_by_memory(build, recall_file, text: str, line: str) -> None:
    live, executor = build({text: [(0, "open", READY, line, text)]})

    live.finish(text, "en")

    assert executor.ran == [line]
    assert store.load(recall_file) == []


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "clear everything"), ("en", "clear all"), ("en", "forget everything"),
        ("en", "what is"), ("en", "delete the file"), ("es", "borrá todo"),
        ("es", "qué es"), ("es", "borrá el archivo"),
    ],
)
def test_ordinary_statements_and_question_starts_are_not_malformed_memory(
    recall_file, language: str, text: str,
) -> None:
    outcome = handler.handle(text, language, MemoryConditions(), path=recall_file)

    assert not outcome.handled and outcome.answer == ""
    assert store.load(recall_file) == []


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "remember that calendar means Google Calendar"),
        ("en", "save this as buy coffee"),
        ("es", "recordá que calendario significa Google Calendar"),
        ("es", "guardá esto como comprar café"),
    ],
)
def test_aliases_and_routines_are_not_consumed_as_malformed_memory(
    recall_file, language: str, text: str,
) -> None:
    outcome = handler.handle(text, language, MemoryConditions(), path=recall_file)

    assert not outcome.handled


@pytest.mark.parametrize(
    ("text", "reply_name"),
    [
        ("remember that project name is", "invalid"),
        ("remember that project name is not maple", "refused"),
        ("do not remember that project name is maple", "refused"),
        ("recordá que el código del proyecto es", "invalid"),
        ("no recordá que el código del proyecto es maple", "refused"),
    ],
)
def test_malformed_or_negated_memory_is_consumed_locally(build, recall_file, text: str, reply_name: str) -> None:
    live, executor = build()
    language = "es" if text.startswith(("no ", "recordá")) else "en"

    report = live.finish(text, language)

    assert store.load(recall_file) == []
    assert executor.ran == []
    assert report.answer == handler.message(language, reply_name)
    assert report.actions == []
