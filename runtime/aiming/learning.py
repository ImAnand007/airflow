from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy

from ..steering.schema import Look
from .dial import Dial, Hub, between, dial_in
from .limits import APART_IN_DEGREES, MOST_UNEVEN, WIDE_ENOUGH_IN_DEGREES


@dataclass(frozen=True, eq=False)
class Pose:
    look: Look
    keys: int                        # sent since the pose before, to the right; negative for the left key


@dataclass(frozen=True, eq=False)
class Learned:
    dial: Dial
    degrees_a_key: float             # to the right with the right key; negative when it turns the other way


def learned_from(poses: Sequence[Pose], hubs: Sequence[Hub]) -> Learned | None:
    """What turns in some poses: it goes around one of the hubs as evenly as the keys were sent; the steadiest one."""
    looks, found = [pose.look for pose in poses], []
    for hub in hubs:
        dial = dial_in(looks, hub)
        rate = _rate(dial, poses) if dial is not None else None
        if rate is not None:
            found.append(Learned(dial, rate))

    return min(found, key=lambda learned: learned.dial.spread, default=None)


def poses_apart(dial: Dial, looks: Sequence[Look]) -> list[Look]:
    """The looks in which it points clearly elsewhere than in the ones before: together they show what is behind it."""
    kept: list[tuple[float, Look]] = []
    for look in looks:
        heading = dial.heading_in(look)
        if heading is not None and all(abs(between(heading - other)) >= APART_IN_DEGREES for other, _ in kept):
            kept.append((heading, look))

    return [look for _, look in kept]


def _rate(dial: Dial, poses: Sequence[Pose]) -> float | None:
    """How many degrees a key turned it, None when it did not turn with them from pose to pose, or not far enough."""
    headings = [dial.heading_in(pose.look) for pose in poses]
    if None in headings:
        return None

    turns = [between(after - before) for before, after in zip(headings, headings[1:], strict=False)]
    rates = [turn / pose.keys for turn, pose in zip(turns, poses[1:], strict=True)]
    middle = float(numpy.median(rates))
    is_even = middle != 0 and all(1 / MOST_UNEVEN <= rate / middle <= MOST_UNEVEN for rate in rates[:-1])
    ends_well = middle != 0 and 0 <= rates[-1] / middle <= MOST_UNEVEN                # it may have come to its end

    return middle if is_even and ends_well and abs(sum(turns)) >= WIDE_ENOUGH_IN_DEGREES else None
