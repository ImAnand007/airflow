from __future__ import annotations

import os

import pytest

from runtime import preferences
from runtime.executor import DONE, FAILED
from runtime.fast import READY
from runtime.live import LiveCommand
from runtime.recall import store, transaction
from runtime.recall.schema import app_scope, fact_for, global_scope
from runtime.recollection import Command, CommandKind, handler, reply
from runtime.recollection.handler import MemoryConditions
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession, action
from tests.support.live_fakes import screen as screen

REMEMBER = "remember that project name is maple"
ASK = "what is the value of my project name"
EDIT = "update the fact project name to oak"
FORGET = "forget the fact project name"
CLEAR = "clear all memory"
NOTES = 'open_app "Notes"'
LINE = 'open_url "https://calendar.google.com"'


class FakeAliasMemory:
    def __init__(self) -> None:
        self.aliases: dict[str, str] = {}
        self.teaches: list[str] = []
        self.forgets: list[tuple[str, str]] = []

    def teach(self, text: str, code: str, resolver) -> str | None:
        self.teaches.append(text)
        line = resolver("google calendar", code)
        if line is None:
            return None
        self.aliases["calendario"] = line
        return line

    def forget(self, name: str, code: str) -> bool:
        self.forgets.append((name, code))
        return self.aliases.pop(name, None) is not None

    def note_use(self, name: str, code: str) -> None:
        return None


class AliasRouter(FakeRouter):
    def __init__(self, target: str | None) -> None:
        super().__init__({})
        self._memory = FakeAliasMemory()
        self.target = target

    def resolve(self, words: str, code: str) -> str | None:
        return self.target


@pytest.fixture
def recall_file(tmp_path, monkeypatch):
    path = tmp_path / "recall.json"
    monkeypatch.setenv("FREEFALL_RECALL", str(path))
    return str(path)


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


@pytest.fixture
def build(recall_file):
    commands = []

    def make(table=None, router=None, **kw):
        executor = FakeExecutor(**kw)
        command = LiveCommand(FakeSession(), executor, router=router or FakeRouter(table or {}),
                              log=lambda *_: None, decide=lambda _: None)
        commands.append(command)
        return command, executor

    yield make
    for command in commands:
        command.close()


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


def test_a_remember_that_is_not_an_alias_still_teaches_the_legacy_alias_when_resolvable(recall_file) -> None:
    router = AliasRouter(LINE)
    executor = FakeExecutor()
    live = LiveCommand(FakeSession(), executor, router=router, log=lambda *_: None, decide=lambda _: None)
    try:
        report = live.finish("remember that calendar is google calendar", "en")
    finally:
        live.close()

    assert router._memory.aliases == {"calendario": LINE}
    assert store.load(recall_file) == []
    assert [entry["line"] for entry in report.actions] == ["remember: " + LINE]


def test_an_unresolvable_alias_target_falls_through_to_a_stored_fact(build, recall_file) -> None:
    router = AliasRouter(None)
    live, _ = build(router=router)

    live.finish("remember that project name is maple", "en")

    assert router._memory.teaches == ["remember that project name is maple"]
    assert [fact.value for fact in store.load(recall_file)] == ["maple"]


def test_legacy_alias_forget_still_works_and_recollection_forget_is_not_hijacked(build, recall_file) -> None:
    transaction.remember(fact_for(global_scope(), "project name", "maple"), recall_file)
    router = AliasRouter(LINE)
    router._memory.aliases["calendario"] = LINE
    live, _ = build(router=router)

    live.finish("olvidate de calendario", "es")
    assert router._memory.forgets == [("calendario", "es")]

    live.finish(FORGET, "en")
    assert router._memory.forgets == [("calendario", "es")]
    assert store.load(recall_file) == []


def test_an_ordinary_command_is_never_hijacked_by_memory(build, recall_file) -> None:
    live, executor = build({"open notes": [(0, "open", READY, NOTES, "open notes")]})

    live.finish("open notes", "en")

    assert executor.ran == [NOTES]
    assert store.load(recall_file) == []


@pytest.mark.parametrize(
    ("text", "reply_name"),
    [
        ("remember that project name is", "invalid"),
        ("do not remember that project name is maple", "refused"),
        ("no recordá que el código del proyecto es maple", "refused"),
    ],
)
def test_malformed_or_negated_memory_is_consumed_locally(build, recall_file, text: str, reply_name: str) -> None:
    live, executor = build()
    language = "es" if text.startswith("no ") else "en"

    report = live.finish(text, language)

    assert store.load(recall_file) == []
    assert executor.ran == []
    assert report.answer == handler.message(language, reply_name)
    assert report.actions == []


def test_partial_memory_speech_neither_fires_actions_nor_drafts(build) -> None:
    cloud = FakeSession()
    live, executor = build({REMEMBER: [(0, "open", READY, NOTES, "open notes")]})
    live.cloud = cloud

    live.update(REMEMBER, "en", quiet_ms=500)
    live.q.join()
    live._maybe_draft(REMEMBER, "en", 500)

    assert executor.ran == [] and cloud.calls == [] and live.fired == {}


def test_dry_run_guide_and_stop_never_mutate_memory(build, recall_file, tmp_path) -> None:
    dry, _ = build(dry_run=True)
    dry_report = dry.finish(REMEMBER, "en")
    assert store.load(recall_file) == []
    assert [entry["status"] for entry in dry_report.actions] == ["dry_run"]

    preferences.save(preferences.Preferences(mode="guide"), str(tmp_path / "settings.json"))
    guided, _ = build()
    guided_report = guided.finish(REMEMBER, "en")
    assert store.load(recall_file) == []
    assert guided_report.answer == handler.message("en", "refused")

    stopped, executor = build()
    executor.stop.set()
    stopped.finish(REMEMBER, "en")
    assert store.load(recall_file) == []


def test_untrusted_access_never_mutates_memory(recall_file) -> None:
    outcome = handler.handle(REMEMBER, "en", MemoryConditions(), path=recall_file, is_trusted=lambda: False)

    assert outcome.handled and outcome.answer == handler.message("en", "refused")
    assert not outcome.changed and store.load(recall_file) == []


def test_forget_reports_a_missing_key_and_only_counts_a_real_change(recall_file) -> None:
    missing = handler.handle(FORGET, "en", MemoryConditions(), path=recall_file,
                             is_trusted=lambda: True)
    assert missing.handled and not missing.changed and missing.status == DONE
    assert missing.answer == handler.message("en", "missing", key="project name")
    assert not os.path.exists(recall_file)

    transaction.remember(fact_for(global_scope(), "project name", "maple"), recall_file)
    present = handler.handle(FORGET, "en", MemoryConditions(), path=recall_file,
                             is_trusted=lambda: True)
    assert present.changed and present.status == DONE
    assert present.answer == reply(Command(CommandKind.FORGET, "project name"), "en")
    assert store.load(recall_file) == []


def test_clear_only_counts_a_real_change(recall_file) -> None:
    empty = handler.handle(CLEAR, "en", MemoryConditions(), path=recall_file,
                           is_trusted=lambda: True)
    assert empty.handled and not empty.changed and empty.status == DONE
    assert empty.answer == reply(Command(CommandKind.CLEAR), "en")
    assert not os.path.exists(recall_file)

    transaction.remember(fact_for(global_scope(), "project name", "maple"), recall_file)
    present = handler.handle(CLEAR, "en", MemoryConditions(), path=recall_file,
                             is_trusted=lambda: True)
    assert present.changed and present.status == DONE
    assert store.load(recall_file) == []

    again = handler.handle(CLEAR, "en", MemoryConditions(), path=recall_file,
                           is_trusted=lambda: True)
    assert again.handled and not again.changed and again.status == DONE


def test_ask_surfaces_an_unreadable_file_as_unavailable(recall_file) -> None:
    with open(recall_file, "w", encoding="utf-8") as file:
        file.write("not json")
    os.chmod(recall_file, 0o600)

    outcome = handler.handle(ASK, "en", MemoryConditions(), path=recall_file,
                             is_trusted=lambda: True)

    assert outcome.handled and not outcome.changed
    assert outcome.answer == handler.message("en", "unavailable")


def test_a_memory_turn_does_not_keep_last_run_usage_or_recent_records(build, recall_file) -> None:
    live, _ = build()
    live.last_run = object()
    recent = []

    class RecordingRecent:
        def record(self, *args) -> None:
            recent.append(args)

    class RecordingMeasurement:
        def __init__(self) -> None:
            self.finished = False

        def finish(self, *args) -> None:
            self.finished = True

        def close(self) -> None:
            return None

    measurement = RecordingMeasurement()
    live.recent = RecordingRecent()
    live.measurement = measurement

    live.finish(REMEMBER, "en")

    assert live.last_run is None and recent == [] and not measurement.finished
