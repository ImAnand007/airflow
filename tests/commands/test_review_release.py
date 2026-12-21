"""A command that ends leaves no review on the executor: an action another caller makes after it
is not refused for a request that is over, while an active review still stays closed until it has
words. No Mac: the executor runs dry and the reader is a fake.
"""
from __future__ import annotations

import pytest

from runtime import target as command_target
from runtime.actions import Action
from runtime.axtree import Snapshot
from runtime.executor import DRY, Executor
from runtime.fast import READY
from runtime.intent_review import IntentReview
from runtime.live import LiveCommand
from tests.support.live_fakes import make, screen as screen


class Reader:
    def front(self) -> dict:
        return {"pid": 1, "bundle_id": "com.example.app", "name": "App"}

    def pump(self, seconds: float) -> None:
        return None


class Brain:
    cloud = False

    def similarities(self, text: str, labels: list[str]) -> list[float]:
        return [0.1 for _ in labels]

    def resolve_reference(self, text: str) -> str:
        return "NONE"


def _snapshot() -> Snapshot:
    return Snapshot(app={"pid": 1, "bundle_id": "com.example.app", "name": "App"}, window="App", elements=[])


def _assessment(text: str = "open the report") -> IntentReview:
    review = IntentReview(_snapshot)
    review.begin(Brain(), Reader(), text, "en")
    return review


def test_an_action_after_a_command_ended_is_not_refused_by_a_stale_review():
    command_target.clear()
    review = _assessment()
    review.end()
    executor = Executor(Reader(), dry_run=True)
    executor.review = review

    result = executor.run(Action("key", text="cmd+l"), None, "en")

    assert result.status == DRY


def test_an_active_review_with_no_words_yet_is_fail_closed():
    review = _assessment("")

    assert review.allows(Action("key", text="cmd+l"), None) is False


@pytest.fixture(autouse=True)
def no_decision_log(monkeypatch):
    monkeypatch.setattr(LiveCommand, "_note", lambda self, note, route, r: None)


def test_a_finished_command_leaves_no_review_on_the_executor():
    lc, executor, session = make({"abrí notas": [(0, "other", READY, 'open_app "Notes"', "abrí notas")]})
    session.brain = Brain()

    lc.finish("abrí notas", "en")

    assert getattr(executor, "review", None) is None
