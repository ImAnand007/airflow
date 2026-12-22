from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from math import hypot

from .limits import LEAST_SHOTS, LEAST_SPAN_IN_SECONDS

STILL_IN_PIXELS = 1.0                # an edge is read to about half a pixel
MOST_ASIDE_IN_PIXELS = 1.5
MOST_ASIDE_SHARE = 0.08
MOST_OFF_IN_PIXELS = 0.8
MOST_OFF_SHARE_OF_A_STEP = 0.35      # what goes in steps is never more than half a step from its mean place
REST_SHARE_OF_A_STEP = 0.15
SHARE_OF_RESTS = 0.3                 # of the times it was seen again: less is one view that came too soon
LONGEST_REST = 1.6                   # in the longest rest it took between two steps: more, and it has stopped


@dataclass(frozen=True)
class Step:
    at: float
    x: float
    y: float


@dataclass(frozen=True)
class Heading:
    way: tuple[float, float]         # of length one
    speed: float                     # in pixels a second
    way_done: float                  # in pixels
    shots: int
    goes_in_steps: bool              # it is seen to rest between two of its places


def heading_of(steps: list[Step]) -> Heading | None:
    """The way and the speed of a thing from its last places, oldest first, or None when they do not agree.

    A thing that turned is followed from its turn on: the longest run of its last places that go one way counts.
    """
    for first in range(len(steps) - LEAST_SHOTS + 1):
        found = _steady(steps[first:])
        if found is not None:
            return found

    return None


def _steady(steps: list[Step]) -> Heading | None:
    first, last = steps[0], steps[-1]
    way_done, span = hypot(last.x - first.x, last.y - first.y), last.at - first.at
    if span < LEAST_SPAN_IN_SECONDS or way_done < 2 * STILL_IN_PIXELS:
        return None

    way = (last.x - first.x) / way_done, (last.y - first.y) / way_done
    along = [(step.x - first.x) * way[0] + (step.y - first.y) * way[1] for step in steps]
    aside = [abs((step.y - first.y) * way[0] - (step.x - first.x) * way[1]) for step in steps]
    if max(aside) > MOST_ASIDE_IN_PIXELS + MOST_ASIDE_SHARE * way_done:
        return None

    moments = [step.at for step in steps]
    if not _goes_on(moments, along):
        return None

    speed = _speed_if_even(moments, along)

    if speed is None:
        return None

    done = [after - before for before, after in pairwise(along)]
    rests = sum(step <= REST_SHARE_OF_A_STEP * max(done) for step in done)

    return Heading(way, speed, way_done, len(steps), rests >= SHARE_OF_RESTS * len(done))


def _goes_on(moments: list[float], along: list[float]) -> bool:
    """Whether it never goes back and has not stopped: what moves in steps rests between them."""
    done = [after - before for before, after in pairwise(along)]
    if min(done) < -STILL_IN_PIXELS:
        return False

    moved_at = [at for at, step in zip(moments[1:], done, strict=True) if step > STILL_IN_PIXELS]
    if len(moved_at) < 2:
        return False
    longest_rest = max(after - before for before, after in pairwise([moments[0], *moved_at]))

    return moments[-1] - moved_at[-1] <= LONGEST_REST * longest_rest


def _speed_if_even(moments: list[float], along: list[float]) -> float | None:
    """The speed of the line that fits its places, None when they are too far from it for one speed."""
    middle, center = sum(moments) / len(moments), sum(along) / len(along)
    spread = sum((at - middle) ** 2 for at in moments)
    speed = sum((at - middle) * (place - center) for at, place in zip(moments, along, strict=True)) / spread
    off = [place - center - speed * (at - middle) for at, place in zip(moments, along, strict=True)]
    typical_off = (sum(each ** 2 for each in off) / len(off)) ** 0.5
    longest_step = max(after - before for before, after in pairwise(along))

    return speed if typical_off <= MOST_OFF_IN_PIXELS + MOST_OFF_SHARE_OF_A_STEP * longest_step else None
