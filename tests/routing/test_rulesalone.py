from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

import pytest

from action.ruled import RulesOnly
from runtime import lang, live as live_module, me
from runtime.live import LiveCommand
from runtime.ownplanner import NEEDS_MODEL
from runtime.result import DRY
from runtime.unaided import DRY_RUN_KEY, NEEDS_A_MODEL_KEY, undone_reason
from tests.support.live_fakes import FakeExecutor, FakeReader, FakeRouter
from tests.support.live_fakes import screen as screen
from tests.support.longtask_fakes import BoardSession, Planner

OPEN = "open notes"
PRESS = "press the second one"
LOUDER = "volume up"
RULES = {
    OPEN: [(0, "open", "ready", 'open_app "Notes"', OPEN)],
    PRESS: [(0, "press", "brain", None, PRESS)],
    "hum": [(0, "none", "brain", None, "hum")],
    LOUDER: [(0, "recipe", "ready", None, LOUDER, 0, "", 0, ("key volumeup",))],
}


def session_of(brain: RulesOnly | Planner, executor: FakeExecutor) -> BoardSession:
    session = BoardSession(brain, rounds=4)
    session.ex, session.reader = executor, FakeReader()

    return session


@contextmanager
def live_of(executor: FakeExecutor, planner: Planner | None,
            on_event: Callable[[str, dict], None] | None = None) -> Iterator[LiveCommand]:
    cloud = session_of(planner, executor) if planner is not None else None
    live = LiveCommand(session_of(RulesOnly(), executor), executor, cloud=cloud, router=FakeRouter(RULES),
                       log=lambda *_: None, on_event=on_event, decide=lambda note: None, forget=lambda: 0,
                       vault_factory=lambda: me.Vault({}))
    try:
        yield live
    finally:
        live.close()


@pytest.fixture(autouse=True)
def pages_to_search(screen: object, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = {**live_module.config(), "scroll_search_pages": 3}
    monkeypatch.setattr(live_module, "config", lambda: settings)


def test_what_a_rule_resolves_runs_with_no_model_and_no_account() -> None:
    executor = FakeExecutor()

    with live_of(executor, None) as live:
        report = live.finish(OPEN, "en")

    assert executor.ran == ['open_app "Notes"'] and report.error == "" and not report.used_brain


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("request_text", [PRESS, "hum"])
def test_what_no_rule_resolves_says_that_it_needs_a_model_and_touches_nothing(language: str, request_text: str) -> None:
    executor = FakeExecutor()

    with live_of(executor, None) as live:
        report = live.finish(request_text, language)

    assert executor.ran == []
    assert report.error == lang.warning_words(language, NEEDS_A_MODEL_KEY)


@pytest.mark.parametrize("language", ["es", "en"])
def test_a_client_can_lead_to_its_accounts_when_what_the_rules_left_needs_a_model(language: str) -> None:
    errors: list[dict] = []

    with live_of(FakeExecutor(), None, lambda kind, told: errors.append(told) if kind == "error" else None) as live:
        live.finish(PRESS, language)

    assert [told.get("reason") for told in errors] == [NEEDS_MODEL]


def test_a_dry_run_does_not_send_the_person_to_choose_an_account_it_would_not_ask() -> None:
    with live_of(FakeExecutor(dry_run=True), None) as live:
        report = live.finish(PRESS, "en")

    assert report.error == lang.warning_words("en", DRY_RUN_KEY)


def test_a_dry_run_shows_the_plan_of_a_known_task_and_asks_for_no_model() -> None:
    shown: list[str] = []

    with live_of(FakeExecutor({"key volumeup": DRY}, dry_run=True), None) as live:
        live.log = shown.append
        report = live.finish(LOUDER, "en")

    assert report.error == ""
    assert any("key volumeup" in line for line in shown)


def test_a_request_that_was_answered_is_not_told_that_it_needs_a_model() -> None:
    with live_of(FakeExecutor(), None) as live:
        live.finish(PRESS, "en")
        assert undone_reason(live, "en")

        live.answers.append("It is Tuesday.")

        assert undone_reason(live, "en") == ""


def test_what_no_rule_resolves_goes_to_the_planner_of_the_account() -> None:
    executor, planner = FakeExecutor(), Planner(["press #2\ndone"])

    with live_of(executor, planner) as live:
        report = live.finish(PRESS, "en")

    assert [turn["transcript"] for turn in planner.turns][:1] == [PRESS]
    assert executor.ran == ["press #2"] and report.error == ""
