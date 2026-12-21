from __future__ import annotations

from collections.abc import Iterator

from runtime.actions import Action, parse
from runtime.executor import Result
from runtime.planner import Call
from tests.support.longtask_fakes import BoardSession, Hands, Planner
from tests.support.point_fakes import BOARD_FRAME


class OriginHands(Hands):
    def __init__(self) -> None:
        super().__init__()
        self.origins: list[list[float] | None] = []

    def run(self, action, snap, lang, wait=True) -> Result:
        self.origins.append(self.point_origin)

        return super().run(action, snap, lang, wait)


class SentPlanner(Planner):
    def plan(self, lang, transcript, snap, history, notes=None, picture=None, system=None) -> Iterator[Action]:
        self.turns.append({"picture": picture, "history": list(history)})
        self.last = Call(provider="fake", model="fake", has_picture=picture is not None)

        yield from parse(self.replies.pop(0) if self.replies else "done")


def test_a_reply_that_lost_its_picture_keeps_points_element_relative() -> None:
    session = BoardSession(Planner(["press #1 300 200", "done"]))
    session.seeing = True
    session.ex = OriginHands()

    session.handle("play a game", "en")

    assert session.ex.origins == [None]


def test_a_reply_that_carried_its_picture_counts_points_from_it() -> None:
    session = BoardSession(SentPlanner(["press #1 300 200", "done"]))
    session.seeing = True
    session.ex = OriginHands()

    session.handle("play a game", "en")

    assert session.ex.origins == [BOARD_FRAME]
