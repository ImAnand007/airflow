from __future__ import annotations

import pytest

from runtime.binding import Binding
from runtime.longtask import AutomaticTurns, MAX_REPEATS
from runtime.progress.tracker import STUCK, UNVERIFIED
from runtime.session import Session
from runtime.snapshot import Snapshot
from tests.support.longtask_fakes import BoardSession, Planner, Quiet


class Lagging(BoardSession):
    _budget = Session._budget
    freeze = False
    switch = False
    last_only = False
    immediate = False

    def __init__(self, count: int) -> None:
        super().__init__(Planner(["press #1"] * (count + 5) + ["done"]))
        self.goal = count
        self.seen: set[int] = set()
        self.uncached = 0

    def _listen(self, snap: Snapshot | None, front: bool = False) -> tuple[object, int]:
        return object(), 0

    def _read_front(self, heard: object) -> Snapshot:
        snapshot = super()._read_front(heard)
        actions = len(self.ex.ran)
        stale = actions and actions not in self.seen and not self.immediate
        self.seen.add(actions)
        if heard is None:
            self.uncached += 1

        value = actions - 1 if stale and (not self.last_only or actions == self.goal) else actions
        switched = self.switch and self.uncached
        snapshot.binding = Binding("window", page="other" if switched else "original")
        if switched:
            value = self.goal
        snapshot.texts = [f"Counter: {0 if self.freeze else value}", f"Unrelated: {actions}"]
        return snapshot


@pytest.mark.parametrize("count", [5, 16, 17, 100, 299])
@pytest.mark.parametrize("last_only", [True, False])
def test_a_delayed_counter_does_not_cause_an_extra_press(count: int, last_only: bool) -> None:
    session = Lagging(count)
    session.last_only = last_only
    report = session.handle(f"Press until the counter reaches {count}", "en", max_rounds=AutomaticTurns(16))

    assert report.finished and not report.no_effect_steps
    assert len(session.ex.ran) == len(session.brain.turns) == count
    assert session.uncached == (1 if last_only else count)


def test_visible_progress_does_not_add_reads_or_waits() -> None:
    session = Lagging(50)
    session.immediate = True
    report = session.handle("Press until the counter reaches 50", "en", max_rounds=AutomaticTurns(16))

    assert report.finished and not session.uncached
    assert not sum(session.reader.pumped)


def test_a_change_of_page_cannot_confirm_the_pending_result() -> None:
    session = Lagging(5)
    session.switch = True
    report = session.handle("Press until the counter reaches 5", "en", max_rounds=AutomaticTurns(16))

    assert not report.finished and report.error == UNVERIFIED
    assert len(session.ex.ran) == 1 and len(session.brain.turns) == 2


def test_a_frozen_counter_keeps_the_original_repeat_limit() -> None:
    session = Lagging(5)
    session.freeze = True
    report = session.handle("Press until the counter reaches 5", "en", max_rounds=AutomaticTurns(16))

    assert not report.finished and report.error == STUCK
    assert len(session.ex.ran) == MAX_REPEATS and session.uncached == 2
    assert sum(session.reader.pumped) == pytest.approx(1.0)


def test_stop_during_confirmation_prevents_another_read_or_action() -> None:
    session = Lagging(5)

    class Interrupted(Quiet):
        def pump(self, seconds: float) -> None:
            if seconds > 0:
                session.ex.stop.set()

    session.reader = Interrupted()
    report = session.handle("Press until the counter reaches 5", "en", max_rounds=AutomaticTurns(16))

    assert report.stopped and not report.finished
    assert len(session.ex.ran) == 1 and not session.uncached


@pytest.mark.parametrize("change", ["page", "window", "url", "pid", "missing", "dialog"])
def test_a_different_surface_cannot_complete_a_press_on_the_first_read(change: str) -> None:
    class Switched(Lagging):
        def _read_front(self, heard: object) -> Snapshot:
            screen = super()._read_front(heard)
            if not self.ex.ran:
                return screen

            screen.texts = ["Counter: 5"]
            if change == "pid":
                screen.app["pid"] += 1
            elif change == "dialog":
                screen.dialog = "sheet"
            else:
                screen.binding = {
                    "page": Binding("window", page="other"),
                    "window": Binding("other", page="original"),
                    "url": Binding("window", page="original", url="https://example.test/new"),
                    "missing": None,
                }[change]
            return screen

    session = Switched(5)
    report = session.handle("Press until the counter reaches 5", "en", max_rounds=AutomaticTurns(16))

    assert not report.finished and report.error == UNVERIFIED
    assert len(session.ex.ran) == 1


def test_a_toggle_readback_can_arrive_on_the_second_observation() -> None:
    class Toggle(Lagging):
        def _read_front(self, heard: object) -> Snapshot:
            screen = super()._read_front(heard)
            screen.elements[0].kind = "checkbox"
            screen.elements[0].selected = bool(self.uncached)
            return screen

    session = Toggle(1)
    session.brain = Planner(["press #1", "done"])
    report = session.handle("adjust Orion", "en", max_rounds=AutomaticTurns(16))

    assert report.finished and not report.no_effect_steps
    assert len(session.ex.ran) == session.uncached == 1


def test_controls_only_planner_sees_a_late_effect_without_screen_text() -> None:
    session = Lagging(5)
    session.brain.sees_content = False
    report = session.handle("Press until the counter reaches 5", "en", max_rounds=AutomaticTurns(16))

    assert report.finished and len(session.brain.turns) == 5
    for turn in session.brain.turns[1:]:
        assert turn["history"][-1] == "The counter changed."
        said = " ".join(turn["history"])
        assert "Counter:" not in said and "Unrelated:" not in said
