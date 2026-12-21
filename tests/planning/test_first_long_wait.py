from collections.abc import Callable, Iterator

import pytest

from runtime.axtree import Snapshot
from runtime.actions import Action
from runtime.longtask import AutomaticTurns, Budget, COST_LIMIT
from tests.support.longtask_fakes import BoardSession, Planner, Quiet, board


class PollingBoard(BoardSession):
    polls = 0
    reads: list[int]

    def __init__(self, brain: Planner) -> None:
        super().__init__(brain)
        self.polls = 0
        self.reads = []

    def _budget(self, rounds: int) -> Budget:
        return Budget(rounds, self.max_pictures, limits={"wait_s": 1.0, "wait_ceiling_s": 4.0})

    def _read_front(self, heard: object) -> Snapshot:
        snapshot = board()
        if 0.25 in self.reader.pumped:
            self.polls += 1
            self.reads.append(len(self.brain.turns))
        count = len(self.ex.ran) + int(self.polls >= 3)
        snapshot.texts = [f"Counter: {count}"]
        return snapshot

    def _settled(self, snap: Snapshot, heard: object, read_back: bool = False) -> Snapshot:
        return self._read_front(heard)


class ScreenPlanner(Planner):
    def __init__(self) -> None:
        super().__init__(["long\npress #1", "press #2\nwait", "press #3\ndone"])
        self.screens: list[tuple[str, ...]] = []
        self.waited: Callable[[], float] = lambda: 0.0
        self.waited_at_calls: list[float] = []

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str], notes: list[str] | None = None,
             picture: str | None = None, system: str | None = None) -> Iterator[Action]:
        """Record the screen and elapsed wait when the planner is called."""
        self.screens.append(tuple(snap.texts))
        self.waited_at_calls.append(self.waited())
        yield from super().plan(lang, transcript, snap, history, notes, picture, system)


class CachedPollingBoard(PollingBoard):
    def _listen(self, snap: Snapshot | None, front: bool = False) -> tuple[str, int]:
        return ("quiet", 0)

    def _read_front(self, heard: object) -> Snapshot:
        if 0.25 in self.reader.pumped and heard is not None:
            snapshot = board()
            snapshot.texts = ["Counter: 2"]
            return snapshot

        return super()._read_front(heard)


def test_a_long_wait_reads_fresh_even_when_the_app_watch_is_quiet() -> None:
    planner = ScreenPlanner()
    session = CachedPollingBoard(planner)
    planner.waited = lambda: sum(session.reader.pumped)

    session.handle("play a game", "en", max_rounds=AutomaticTurns(6))

    assert session.reads[:3] == [2, 2, 2]
    assert planner.screens[-1] == ("Counter: 3",)
    assert planner.waited_at_calls[-1] <= 0.75


@pytest.mark.parametrize("automatic", [True, False])
def test_first_long_wait_polls_until_the_other_side_moves_before_planning(automatic: bool) -> None:
    planner = ScreenPlanner()
    session = PollingBoard(planner)
    planner.waited = lambda: sum(session.reader.pumped)

    session.handle("play a game", "en", max_rounds=AutomaticTurns(6) if automatic else None)

    assert session.polls >= 3
    assert session.reads[:3] == [2, 2, 2]
    assert planner.screens == [("Counter: 0",), ("Counter: 1",), ("Counter: 3",)]
    assert planner.waited_at_calls[-1] <= 0.75
    assert session.ex.ran == ["press #1", "press #2", "press #3"]


def test_a_new_effect_does_not_disable_rechecking_after_the_first_wait() -> None:
    budget = Budget(4, 16)
    budget.lengthen()
    budget.advance(2, True)
    budget.wait()

    assert budget.can_recheck(2)


class CeilingBoard(BoardSession):
    def _budget(self, rounds: int) -> Budget:
        return Budget(rounds, self.max_pictures, limits={
            "rounds": 3, "wait_s": 1.0, "wait_ceiling_s": 0.5, "most_usd": 0.5,
        })


def test_a_long_wait_replans_at_the_ceiling_and_counts_planner_turns() -> None:
    planner = Planner(["long\npress #1", "wait", "wait", "press #2"])
    session = CeilingBoard(planner)
    session.advancing = False

    session.handle("play a game", "en", max_rounds=AutomaticTurns(3))

    assert len(planner.turns) == 3
    assert session.ex.ran == ["press #1"]
    assert sum(session.reader.pumped) == 1.0


def test_a_stop_during_the_first_long_wait_prevents_another_planner_call() -> None:
    planner = Planner(["long\npress #1", "wait", "press #2"])
    session = CeilingBoard(planner)

    class StopOnFirstSlice(Quiet):
        def pump(self, seconds: float) -> None:
            super().pump(seconds)
            if seconds > 0:
                session.ex.stop.set()

    session.reader = StopOnFirstSlice()
    report = session.handle("play a game", "en", max_rounds=AutomaticTurns(3))

    assert report.stopped
    assert len(planner.turns) == 2
    assert session.reader.pumped == [0.0, 0.25]


def test_the_cost_ceiling_prevents_waiting_and_another_planner_call() -> None:
    planner = Planner(["long\npress #1", "wait", "press #2"], cost=0.25)
    session = CeilingBoard(planner)

    report = session.handle("play a game", "en", max_rounds=AutomaticTurns(3))

    assert report.error == COST_LIMIT.format(dollars=0.5)
    assert len(planner.turns) == 2
    assert sum(session.reader.pumped) == 0.0


def test_a_slow_screen_read_counts_toward_the_wait_ceiling() -> None:
    class SlowBoard(BoardSession):
        seconds = 0.0

        def _budget(self, rounds: int) -> Budget:
            return Budget(rounds, self.max_pictures, limits={"wait_ceiling_s": 0.3}, clock=lambda: self.seconds)

        def _read_front(self, heard: object) -> Snapshot:
            if 0.25 in self.reader.pumped:
                self.seconds += 0.35
            return super()._read_front(heard)

    planner = Planner(["long\npress #1", "wait", "done"])
    session = SlowBoard(planner)
    session.advancing = False

    session.handle("play a game", "en", max_rounds=AutomaticTurns(3))

    assert len(planner.turns) == 4
    assert sum(session.reader.pumped) == 0.25


def test_a_private_long_wait_does_not_replan_before_the_ceiling() -> None:
    class PrivateBoard(CeilingBoard):
        def _budget(self, rounds: int) -> Budget:
            return Budget(rounds, self.max_pictures, limits={"wait_ceiling_s": 4.0})

        def _is_private_page(self, url: str | None, bundle_id: str | None) -> bool:
            return True

    class StopAfterThreeSlices(Quiet):
        def pump(self, seconds: float) -> None:
            super().pump(seconds)
            if sum(self.pumped) >= 0.75:
                session.ex.stop.set()

    planner = Planner(["long\nwait", "wait", "wait"])
    session = PrivateBoard(planner)
    session.reader = StopAfterThreeSlices()

    session.handle("play a game", "en", max_rounds=AutomaticTurns(3))

    assert len(planner.turns) == 1
    assert all(not turn["history"] for turn in planner.turns)


def test_a_private_screen_change_ends_the_local_wait_without_sharing_it() -> None:
    class PrivateBoard(PollingBoard):
        def _is_private_page(self, url: str | None, bundle_id: str | None) -> bool:
            return True

    class PrivatePlanner(Planner):
        def __init__(self) -> None:
            super().__init__(["long\nwait", "done"])
            self.snapshots: list[tuple[tuple[str, ...], tuple[str, ...]]] = []

        def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str], notes: list[str] | None = None,
                 picture: str | None = None, system: str | None = None) -> Iterator[Action]:
            """Record the content actually passed to the planner."""
            self.snapshots.append((tuple(snap.texts), tuple(element.label for element in snap.elements)))
            yield from super().plan(lang, transcript, snap, history, notes, picture, system)

    planner = PrivatePlanner()
    session = PrivateBoard(planner)

    session.handle("play a game", "en", max_rounds=AutomaticTurns(3))

    assert session.reads[:3] == [1, 1, 1]
    assert len(planner.turns) == 4
    assert sum(session.reader.pumped) <= 0.75
    assert planner.snapshots[:3] == [((), ()), ((), ()), ((), ())]
