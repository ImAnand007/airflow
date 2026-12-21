from __future__ import annotations

from runtime import look
from runtime.revision import Revision
from tests.support.longtask_fakes import BoardSession, Planner


class SupersededPictureBoard(BoardSession):
    """A seeing session whose words change while the picture of this round is taken."""

    seeing = True

    def __init__(self, brain, rounds: int = 3) -> None:
        super().__init__(brain, rounds)
        self.revision = Revision()

    def _take_picture(self, snapshot) -> look.Picture:
        self.revision.change()
        return super()._take_picture(snapshot)


def test_a_picture_taken_for_words_that_changed_marks_the_request_stopped() -> None:
    session = SupersededPictureBoard(Planner(["press #1"]))

    report = session.handle("play a game", "en")

    assert report.stopped and report.note == look.NOT_TAKEN
