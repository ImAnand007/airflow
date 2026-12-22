from __future__ import annotations

from collections.abc import Callable

import pytest

from runtime.actions import parse_line
from runtime.desktopstate.guard import record_revision
from runtime.lookidentity import WINDOW_ROLE
from runtime.perception.regions import regions_for
from runtime.perception.repaint import Repaint
from runtime.perception.turn import VisualTurn
from runtime.revision import located
from runtime.screencache import ScreenCache
from runtime.snapshot import Element, Snapshot
from runtime.surface import SURFACE_KIND
from tests.support.editor import TurnScreen, WatchFactory, view
from tests.support.revisions import Streams
from tests.vision.test_repaint import APP, PAGE

LINE = parse_line("press #2 50 50")


def _element(number: int, name: str) -> Element:
    return Element(number, "AXCheckBox", "checkbox", name, frame=[45.0, 45.0, 10.0, 10.0], handle=name, in_web=True)


def _pictured_window(number: int) -> Element:
    """The window as only a picture shows it: no read of the tree lists it."""
    return Element(number, WINDOW_ROLE, SURFACE_KIND, "the whole window", frame=[0.0, 0.0, 100.0, 100.0])


def _shown_after_the_wait(*, has_come: bool = True, is_open: Callable[..., bool] = lambda *_: True,
                          binding: object = PAGE) -> tuple[Snapshot, Snapshot | None]:
    """The screen a press on a point was planned on, and the one it may run on after its place was drawn again."""
    cache, factory = ScreenCache(make_observer=Streams()), WatchFactory()
    turn = VisualTurn(lambda: False, factory, cache, Repaint(is_open_point=is_open, has_come=lambda: has_come))
    planned = Snapshot(APP, "Board", [_element(1, "Clock"), _pictured_window(2)], binding=PAGE)
    record_revision(planned, cache.watch(APP["pid"]))
    turn.arm(planned, cache)
    turn.begin(TurnScreen(), planned, view())
    factory.watches[-1].changed_regions.update(regions_for(LINE, planned))

    def read() -> Snapshot:
        return Snapshot(APP, "Board", [_element(1, "Clock"), _element(2, "Select the course")], binding=binding)

    return planned, turn.confirmed(LINE, planned, None, read)


def test_a_click_runs_on_the_control_that_came_up_at_the_place_it_waited_for() -> None:
    planned, fresh = _shown_after_the_wait()

    assert fresh is not None and fresh.get(2).label == "Select the course"
    assert fresh.get(located(LINE, planned, fresh).target).kind == SURFACE_KIND


def test_a_click_that_waited_for_nothing_does_not_run_on_a_place_that_was_drawn_again() -> None:
    assert _shown_after_the_wait(has_come=False)[1] is None


def test_a_click_does_not_run_on_what_came_with_a_risk_on_another_page_or_with_the_strict_gates(
        monkeypatch: pytest.MonkeyPatch) -> None:
    assert _shown_after_the_wait(is_open=lambda *_: False)[1] is None
    assert _shown_after_the_wait(binding=None)[1] is None

    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    assert _shown_after_the_wait()[1] is None


def test_the_risk_of_what_came_is_judged_on_the_read_that_shows_it() -> None:
    judged = []

    _shown_after_the_wait(is_open=lambda action, snapshot, origin: judged.append((action.target, snapshot)) or True)

    (target, snapshot), = judged
    assert snapshot.get(target).kind == SURFACE_KIND and snapshot.get(2).label == "Select the course"
