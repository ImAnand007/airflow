from __future__ import annotations

from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path

import pytest

from runtime.moving.limits import PlaceLimits
from runtime.moving.pace import Pace
from runtime.placing.keeper import Keeper as PlacingKeeper
from runtime.placing.placer import Placer
from runtime.placing.placer import Senses as PlacingSenses
from runtime.placing.standin import StandIn
from runtime.steering.keeper import Keeper as SteeringKeeper
from runtime.steering.pilot import Pilot, Senses
from runtime.sturdy import SturdySurface
from tests.moving.fakes import Clock
from tests.moving.worlds import page
from tests.support.waiting import wait_until

BOUNDS = (0.0, 0.0, 100.0, 100.0)


def broken() -> None:
    raise ZeroDivisionError


def steering_keeper() -> SteeringKeeper:
    clock, keeper = Clock(), SteeringKeeper(nullcontext, lambda: False)
    keeper.start(Pilot(Senses(broken, lambda key: True, clock, clock.pump, lambda: None, BOUNDS)))

    return keeper


def placing_keeper() -> PlacingKeeper:
    clock, keeper = Clock(), PlacingKeeper(nullcontext, lambda: False)
    keeper.start(StandIn(Placer(PlacingSenses(broken, lambda key: True, clock, clock.pump, lambda: None, BOUNDS))))

    return keeper


@pytest.mark.parametrize("started", [steering_keeper, placing_keeper])
def test_what_breaks_on_the_thread_of_a_keeper_is_known_to_whoever_stops_it(started: Callable[[], object]) -> None:
    keeper = started()

    assert wait_until(lambda: keeper.fault is not None)
    keeper.stop()
    assert isinstance(keeper.fault, ZeroDivisionError)


@pytest.mark.parametrize(("verb", "loop"), [("steer", "_steering"), ("place", "_placing")])
def test_a_line_whose_keeper_broke_is_not_taken_again(verb: str, loop: str, tmp_path: Path,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_LOGS", str(tmp_path))
    clock = Clock()
    surface = SturdySurface(Pace(clock, clock, lambda: False), None, PlaceLimits())
    getattr(surface, loop).fault = ZeroDivisionError()

    surface.begin(page(), None)

    assert surface._broken == {verb} and getattr(surface, loop).fault is None
    assert verb in (tmp_path / "failures.jsonl").read_text()
