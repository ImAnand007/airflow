from __future__ import annotations

from runtime.planner import Call
from runtime.snapshot import Snapshot
from tests.planning.test_onwatch import DECLINES_AT, REQUEST, WAITED_FOR
from tests.support.watch_fakes import TimedPlanner, WatchedPage

PAGE_BACKUP = "press #3"
LOOKS_BEFORE_IT_WAITS = 6
NOT_DONE = 0.0


class RescuablePlanner(TimedPlanner):
    """A planner of the account whose stuck tasks are planned with more thought for some turns."""

    provider, model, reasoning = "openrouter", "vendor/model", False
    is_rescued = was_rescued = False

    def escalate(self, model: str) -> None:
        self.is_rescued = self.was_rescued = True

    def restore(self) -> None:
        self.is_rescued = False


def _two_places(now: float, ran: list[str]) -> str:
    if PAGE_BACKUP in ran:
        return "Backup paged"

    place = "Overview" if len(ran) % 2 == 0 else "Sensors"

    return f"{place} | Samir Declined" if now >= DECLINES_AT else place


def _looks_in_two_places_and_then_waits(snapshot: Snapshot, turn: int) -> str:
    if "Backup paged" in snapshot.texts:
        return "done"
    if "Samir Declined" in snapshot.texts:
        return PAGE_BACKUP

    return ("press #1", "press #2")[turn % 2] if turn < LOOKS_BEFORE_IT_WAITS else WAITED_FOR


def test_a_task_that_went_in_circles_and_then_waits_on_watch_is_not_ended_as_stuck() -> None:
    planner = RescuablePlanner(_looks_in_two_places_and_then_waits)
    planner.last = Call()
    page = WatchedPage(planner, _two_places, probability_done=NOT_DONE)

    report = page.ask(REQUEST)

    assert planner.was_rescued and not planner.is_rescued
    assert report.finished and not report.error
    assert page.ex.ran[-1] == PAGE_BACKUP and page.reader.now >= DECLINES_AT
