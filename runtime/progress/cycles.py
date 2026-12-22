from __future__ import annotations

from dataclasses import dataclass
from itertools import cycle, takewhile
from math import dist

from .. import clickmark, ground
from ..actions import Action
from ..longtask import MAX_REPEATS
from ..snapshot import Snapshot

SAME_PLACE_DISTANCE = 60     # looser than an aim: only clicks that undo each other are counted
UNDONE_CLICKS = (
    "Your last {count} clicks at one place all landed: one turned it on and the next turned it off again. The aim was "
    "right, so do not click there again. To leave only that chosen, click an empty place and then there once, both in "
    "one reply; if it is already as needed, act on the next control.")
CYCLE = "The last {width} action(s) repeated {count} times in a cycle. Choose another approach."


@dataclass(frozen=True)
class Cycle:
    halts: bool
    width: int | None


def repeated_cycle(attempts: list[tuple[int, int]], fingerprint: int, repeated_without_effect: bool) -> Cycle:
    """Classify the recent attempts as a fresh, warned about or halting cycle.

    Args:
        attempts: The operation and screen fingerprint of each recent step.
        fingerprint: The screen fingerprint of the state about to be acted on again.
        repeated_without_effect: Whether the same operation ran with no change on screen.

    Returns:
        Whether the loop must stop, and the width of the cycle, None when there is none.
    """
    if repeated_without_effect and len(attempts) >= MAX_REPEATS:
        if all(operation == attempts[-1][0] for operation, _ in attempts[-MAX_REPEATS:]):
            return Cycle(halts=True, width=1)

    shortest = None
    for width in range(1, len(attempts) // 2 + 1):
        if attempts[-width][1] != fingerprint:
            continue

        period = attempts[-width:]
        if attempts[-width * 2:] != period * 2:
            continue
        if attempts[-width * MAX_REPEATS:] == period * MAX_REPEATS:
            return Cycle(halts=True, width=width)

        shortest = shortest or width

    return Cycle(halts=False, width=shortest)


class PlaceClicks:
    def __init__(self) -> None:
        self._point: ground.Point | None = None
        self._screens: list[int] = []

    def add(self, action: Action, snapshot: Snapshot | None, screen: int) -> None:
        """Remember what a click was made on, starting over when it is somewhere else or another kind of step."""
        point = _clicked_point(action, snapshot)
        if point is None or self._point is None or dist(point, self._point) > SAME_PLACE_DISTANCE:
            self._screens = []

        self._point = point
        if point is not None:
            self._screens.append(screen)

    def notes(self, screen: int) -> list[str]:
        """What to tell the planner once its clicks at one place only undo each other, else nothing."""
        latest_first = [screen, *reversed(self._screens)]
        last_two = latest_first[:2]
        going_round = takewhile(lambda pair: pair[0] == pair[1], zip(latest_first, cycle(last_two)))
        count = len(list(going_round)) - 1
        if len(set(last_two)) < 2 or count < MAX_REPEATS:
            return []

        return [UNDONE_CLICKS.format(count=count)]


def _clicked_point(action: Action, snapshot: Snapshot | None) -> ground.Point | None:
    click = clickmark.for_action(action)
    if click is None or snapshot is None or (element := snapshot.get(click.target)) is None:
        return None

    return ground.relative(element.frame, click.point).point
