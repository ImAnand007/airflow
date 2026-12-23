from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from runtime import preferences
from runtime.actions import Action
from runtime.closing import DEFAULT_UNFINISHED, closing_answer
from runtime.fast import config
from runtime.longtask import COST_LIMIT, MOST_DOLLARS, Budget
from runtime.planner import Call
from runtime.session_types import Report
from tests.support.closing_fakes import Closed, closing
from tests.support.longtask_fakes import BoardSession, Planner


@pytest.fixture(autouse=True)
def settings_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "settings.json"
    monkeypatch.setenv("AIRFLOW_SETTINGS", str(path))
    preferences.reset()
    yield path
    preferences.reset()


def save_limit(dollars: float) -> None:
    preferences.save(preferences.Preferences(most_usd=dollars))


def cost_limited(lang: str) -> Report:
    return Report(lang=lang, transcript="do it", error=COST_LIMIT.format(dollars=10.0), cost_usd=10.2)


def test_the_shipped_limit_and_its_fallback_are_ten_dollars() -> None:
    assert config()["long_task"]["most_usd"] == MOST_DOLLARS == 10.0
    assert Budget(3, 3).most_usd == 10.0


def test_a_saved_limit_applies_to_the_next_request_and_not_to_the_running_one() -> None:
    running = Budget(3, 3)

    save_limit(5.0)

    assert running.most_usd == 10.0
    assert Budget(3, 3).most_usd == 5.0


def test_a_saved_limit_ends_the_request_when_it_is_reached() -> None:
    save_limit(5.0)
    budget = Budget(3, 3)

    assert not budget.is_spent(1.0, 4.99)
    assert budget.is_spent(1.0, 5.0)
    assert budget.spent_note(1.0, 5.0) == COST_LIMIT.format(dollars=5.0)


def test_no_limit_lets_a_request_spend_and_still_ends_it_on_time() -> None:
    save_limit(0.0)
    budget = Budget(3, 3)

    assert not budget.is_spent(1.0, 1_000_000.0)
    assert budget.is_spent(budget.longest_s, 0.0)


@pytest.mark.parametrize(("lang", "words"), [
    ("en", "I stopped: this request reached its limit of US$10. You can change it in Settings."),
    ("es", "Paré: este pedido llegó a su límite de US$10. Podés cambiarlo en Ajustes."),
])
def test_a_request_that_reached_its_cost_limit_says_the_amount_and_where_to_change_it(
        lang: str, words: str) -> None:
    brain, report = Closed(), cost_limited(lang)

    closing_answer(closing(brain, report, budget=Budget(4, 4, long=True)))

    assert brain.turns == [] and report.answer == words


def test_another_error_past_the_cost_limit_keeps_the_unfinished_words() -> None:
    report = cost_limited("en")
    report.error = "boom"

    closing_answer(closing(Closed(), report, budget=Budget(4, 4, long=True)))

    assert report.answer == DEFAULT_UNFINISHED


def test_a_session_that_spends_its_limit_tells_the_user_the_amount() -> None:
    session = BoardSession(Planner(["long\npress #1", "press #2", "press #3"], cost=0.3), rounds=5)

    report = session.handle("play a game", "en")

    assert report.error == COST_LIMIT.format(dollars=0.5)
    assert "US$0.5." in report.answer and "Settings" in report.answer


class TokenPlanner(Planner):
    """A planner of an API that reports how many tokens it used and no dollars."""

    def __init__(self, replies: list[str], usage: Call) -> None:
        super().__init__(replies)
        self.usage = usage

    def plan(self, *arguments: object, **options: object) -> Iterator[Action]:
        lines = super().plan(*arguments, **options)
        first = next(lines)
        self.last = replace(self.usage)
        yield first
        yield from lines


@pytest.mark.parametrize(("provider", "model"), [
    ("anthropic", "claude-opus-5-5"), ("openai", "gpt-6.2-sol"), ("gemini", "gemini-3.5-flash-lite"),
])
def test_the_limit_ends_a_request_whose_api_reports_tokens_and_no_dollars(provider: str, model: str) -> None:
    usage = Call(provider=provider, model=model, prompt_tokens=100_000, completion_tokens=100_000, usage_reported=True)
    replies = ["long\npress #1", *(f"press #{number}" for number in range(2, 9))]

    report = BoardSession(TokenPlanner(replies, usage), rounds=8).handle("play a game", "en")

    assert report.error == COST_LIMIT.format(dollars=0.5)
    assert report.cost_usd >= 0.5
