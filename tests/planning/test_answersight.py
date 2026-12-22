from __future__ import annotations

from runtime.progress.messages import ANSWER_SIGHT_HINT
from runtime.session import Report
from tests.support.longtask_fakes import BoardSession, Planner


class SightSession(BoardSession):
    def _read(self, cloud: bool) -> tuple[str, list[str]]:
        return "Page text: 42", ["42"]


def test_an_answer_with_no_sight_is_asked_once_to_read_or_look() -> None:
    planner = Planner(['answer "It is 42"', 'answer "It is 42"\ndone'])
    session = SightSession(planner)

    report: Report = session.handle("What is the number?", "en")

    assert report.answer == "It is 42"
    assert len(planner.turns) == 2
    assert any(ANSWER_SIGHT_HINT in line for line in planner.turns[1]["history"])


def test_an_answer_after_a_read_is_accepted_unchanged() -> None:
    planner = Planner(['read', 'answer "42"\ndone'])
    session = SightSession(planner)

    report: Report = session.handle("What is the number?", "en")

    assert report.answer == "42"
    assert len(planner.turns) == 2
    assert all(ANSWER_SIGHT_HINT not in line for line in planner.turns[1]["history"])
