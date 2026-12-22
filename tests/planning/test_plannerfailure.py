from __future__ import annotations

import pytest

from runtime.errors import BrainError, OverBudget, Unanswered
from runtime.lang import document
from tests.support.longtask_fakes import BoardSession, Planner


class Failing(Planner):
    def __init__(self, error: BrainError) -> None:
        super().__init__([])
        self.error = error

    def plan(self, lang, transcript, snap, history, notes=None, picture=None, system=None):
        self.turns.append({"transcript": transcript})
        raise self.error
        yield


FAILURES = [
    (BrainError("openrouter HTTP 401: No auth credentials found", 401), "account_refused"),
    (BrainError("gemini HTTP 403", 403), "account_refused"),
    (BrainError("openrouter HTTP 402: Insufficient credits", 402), "no_credit"),
    (BrainError("groq HTTP 429", 429), "rate_limited"),
    (BrainError("openrouter HTTP 503", 503), "unanswered"),
    (Unanswered("openrouter: ConnectError"), "unanswered"),
    (OverBudget("Monthly API budget reached, pending or incomplete"), "over_budget"),
]


@pytest.mark.parametrize("lang", ["es", "en"])
@pytest.mark.parametrize(("error", "phrase"), FAILURES)
def test_a_planner_that_failed_is_told_and_shown_in_the_persons_language(
    lang: str, error: BrainError, phrase: str,
) -> None:
    report = BoardSession(Failing(error)).handle("play a game", lang)

    assert report.error == report.answer == document(lang)["answers"][phrase]
    assert report.note == str(error)


@pytest.mark.parametrize(("error", "phrase"), FAILURES)
def test_a_planner_that_cannot_answer_is_not_asked_for_closing_words(error: BrainError, phrase: str) -> None:
    planner = Failing(error)

    BoardSession(planner).handle("play a game", "en")

    assert len(planner.turns) == 1


def test_the_services_reason_is_kept_without_what_it_quotes() -> None:
    error = BrainError('openrouter HTTP 401: the key "sk-secret" is wrong', 401)

    report = BoardSession(Failing(error)).handle("play a game", "en")

    assert report.note == 'openrouter HTTP 401: the key "…" is wrong'


def test_a_failure_with_no_words_of_its_own_keeps_its_reason() -> None:
    report = BoardSession(Failing(BrainError("openrouter HTTP 404: No endpoints", 404))).handle("play a game", "en")

    assert report.error == "openrouter HTTP 404: No endpoints"
    assert report.answer == document("en")["answers"]["unfinished"]
