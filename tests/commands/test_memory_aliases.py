from __future__ import annotations

from runtime.fast import READY
from runtime.live import LiveCommand
from runtime.recall import store, transaction
from runtime.recall.schema import fact_for, global_scope
from tests.support.live_fakes import FakeExecutor, FakeSession, screen as screen
from tests.support.memory_commands import (
    FORGET,
    LINE,
    REMEMBER,
    AliasRouter,
    build as build,
    clean_preferences as clean_preferences,
    recall_file as recall_file,
)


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
