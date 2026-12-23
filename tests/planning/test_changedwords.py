from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime.actions import Action
from runtime.errors import Interrupted
from runtime.longtask import AutomaticTurns
from runtime.revision import Revision
from tests.support.longtask_fakes import BoardSession, Planner

TASK = AutomaticTurns(16)


class LeftPlanner(Planner):
    """A planner whose request is no longer wanted while it works out a reply."""

    revision: Revision

    def plan(self, *arguments: object, **options: object) -> Iterator[Action]:
        yield from super().plan(*arguments, **options)
        self.revision.change()
        raise Interrupted("The request changed")


def session_with(brain: Planner) -> BoardSession:
    session = BoardSession(brain)
    session.revision = Revision(session.ex.stop)

    return session


@pytest.mark.parametrize(("request_text", "language"), [("open the board", "en"), ("abrí el tablero", "es")])
def test_a_request_whose_words_changed_while_the_planner_thought_tells_nothing(request_text: str, language: str) -> None:
    brain = LeftPlanner([""])
    session = session_with(brain)
    brain.revision = session.revision

    report = session.handle(request_text, language, max_rounds=TASK)

    assert report.stopped and not report.finished
    assert (report.error, report.answer, session.ex.ran) == ("", "", [])


def test_a_planner_is_not_asked_again_for_words_that_changed_during_a_wait() -> None:
    session = session_with(Planner(["press #1", "press #2"]))
    session.reader.pump = lambda seconds: session.revision.change() if session.ex.ran else None

    report = session.handle("open the board", "en", max_rounds=TASK)

    assert report.stopped and len(session.brain.turns) == 1 and session.ex.ran == ["press #1"]
