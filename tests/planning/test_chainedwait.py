from __future__ import annotations

from runtime.longtask import AutomaticTurns, Budget
from runtime.snapshot import Snapshot
from tests.support.longtask_fakes import BoardSession, Planner, Quiet

LIMITS = {"wait_s": 1.0, "wait_ceiling_s": 16.0, "most_usd": 0.5, "continue_on_progress": True}


class Game(BoardSession):
    """The other side answers each move once this long was waited, and at once by default."""

    answers_after_s = 0.0
    limits: dict[str, object] = LIMITS

    def __init__(self, *replies: str) -> None:
        super().__init__(Planner(replies))
        self.reader = Quiet()

    def _budget(self, rounds: int) -> Budget:
        return Budget(rounds, self.max_pictures, limits=self.limits)

    def _read_front(self, heard: object) -> Snapshot:
        shown = super()._read_front(heard)
        if self.ex.ran and sum(self.reader.pumped) >= self.answers_after_s:
            shown.texts.append(f"answer {len(self.ex.ran)}")

        return shown

    def _settled(self, snap: Snapshot, heard: object, read_back: bool = False) -> Snapshot:
        return self._read_front(heard)

    def told(self, turn: int) -> str:
        return " ".join(self.brain.turns[turn]["history"])


def test_a_wait_after_a_move_that_was_already_answered_goes_back_to_the_planner() -> None:
    game = Game("long\npress #1\nwait", "done")

    game.handle("play a game", "en", max_rounds=AutomaticTurns(6))

    assert sum(game.reader.pumped) <= 1.0
    assert game.brain.turns[1]["snap"].texts == ["Counter: 1", "answer 1"]


def test_a_wait_after_a_move_ends_with_the_answer_and_says_so() -> None:
    game = Game("long\npress #1\nwait", "done")
    game.answers_after_s = 0.5

    game.handle("play a game", "en", max_rounds=AutomaticTurns(6))

    assert sum(game.reader.pumped) == 0.5
    assert "Visible text changed" in game.told(1).rpartition("press #1")[2]
    assert "nothing new yet" not in game.told(1)


def test_a_wait_of_its_own_still_waits_for_a_slow_answer() -> None:
    game = Game("long\npress #1\nwait", "wait", "done")
    game.answers_after_s = 9.0

    game.handle("play a game", "en", max_rounds=AutomaticTurns(6))

    assert sum(game.reader.pumped) == 9.0
    assert "nothing new yet" in game.told(1)
    assert len(game.brain.turns) == 3


def test_moves_that_each_end_with_a_wait_keep_renewing_the_allowance() -> None:
    game = Game("long\npress #1\nwait", *[f"press #{number}\nwait" for number in range(2, 9)], "done")
    game.limits = {**LIMITS, "rounds": 3, "longest_s": 600}

    report = game.handle("play a game", "en", max_rounds=AutomaticTurns(3))

    assert len(game.ex.ran) == 8
    assert report.finished and not report.error
