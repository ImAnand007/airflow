from __future__ import annotations

from runtime.judge import questions
from runtime.judge.local import LocalJudge
from runtime.judge.schema import Evidence


def test_predicate_questions_are_unknown_locally() -> None:
    asked = [questions.task_done(), questions.step_done(), questions.addressed(),
             questions.intent_complete()]

    answers = LocalJudge().decide(asked, Evidence(text="something"), 1.0)

    assert [answer.probability for answer in answers] == [0.5, 0.5, 0.5, 0.5]


def test_needs_replan_is_never_suggested_locally() -> None:
    answer = LocalJudge().decide([questions.needs_replan()], Evidence(text="the screen changed"), 1.0)[0]

    assert answer.probability == 0.0


def test_outcome_is_never_suggested_locally() -> None:
    answer = LocalJudge().decide([questions.outcome()], Evidence(text="find me a place to eat"), 1.0)[0]

    assert answer.probability == 0.0


def test_risky_evidence_scores_the_highest_level() -> None:
    answer = LocalJudge().decide([questions.risk(3)], Evidence(text="Delete this file"), 1.0)[0]

    assert answer.score == 2.0


def test_plain_evidence_scores_no_risk() -> None:
    answer = LocalJudge().decide([questions.risk(3)], Evidence(text="Open the menu"), 1.0)[0]

    assert answer.score == 0.0


def test_empty_evidence_scores_no_risk() -> None:
    answer = LocalJudge().decide([questions.risk(3)], Evidence(), 1.0)[0]

    assert answer.score == 0.0


def test_a_choice_question_gets_no_pick() -> None:
    answer = LocalJudge().decide([questions.target(("a", "b"))], Evidence(text="a"), 1.0)[0]

    assert answer.choice is None


def test_local_answers_carry_their_backend() -> None:
    answers = LocalJudge().decide([questions.risk(3), questions.task_done()], Evidence(text="Pay now"), 1.0)

    assert [answer.backend for answer in answers] == ["local", "local"]
