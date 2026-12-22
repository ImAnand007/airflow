from __future__ import annotations

from dataclasses import dataclass
from math import dist, hypot

import numpy

from .blobs import Blob, blobs_of
from .limits import (LARGEST_SHARE_OF_WINDOW, LEAST_ALIKE_IN_A_SCROLL, LEAST_APART_IN_SECONDS,
                     LEAST_AREA_IN_PIXELS, LEAST_LEVELS_APART, LEAST_SHOTS, LEAST_WAY_IN_POINTS, MOST_MOVERS, MOST_THINGS)
from .path import Heading, Step, heading_of
from .reel import Shot
from .schema import Mover

ALONG_AN_AXIS = 0.94                 # of a way of length one: from here it goes across, or up or down
MOST_GROWTH = 1.8                    # between two views of one thing
FASTEST_IN_PIXELS = 300.0            # a second: faster, two views no longer show the same thing for sure
CLEARLY_NEARER = 2.0
SAME_SPEED = 0.15


@dataclass(frozen=True)
class _Followed:
    now: Blob
    heading: Heading


def movers_in(shots: list[Shot]) -> tuple[Mover, ...]:
    """What moves steadily in the last views of a window, the most certain first; empty when it cannot be told.

    Args:
        shots: The views, oldest first, the last one of the moment the places are given for.
    """
    shots = _spread(shots)
    if len(shots) < LEAST_SHOTS:
        return ()

    seen = _things_in(shots)
    if not all(seen[-LEAST_SHOTS:]):
        return ()

    moments = [shot.at for shot in shots]
    followed = [_Followed(blob, heading) for blob in seen[-1] if (heading := _heading(blob, seen, moments)) is not None]
    movers = [_mover(each, shots[-1]) for each in sorted(followed, key=_certainty, reverse=True)
              if each.heading.way_done * _points_a_pixel(shots[-1]) >= LEAST_WAY_IN_POINTS]

    return () if _is_a_scroll(movers) else tuple(movers[:MOST_MOVERS])


def _spread(shots: list[Shot]) -> list[Shot]:
    """The views with none too close to the one after it, the last one always among them."""
    kept: list[Shot] = []
    for shot in reversed(shots):
        if not kept or kept[-1].at - shot.at >= LEAST_APART_IN_SECONDS:
            kept.append(shot)

    return kept[::-1]


def _things_in(shots: list[Shot]) -> list[list[Blob]]:
    """The things of each view that are not there most of the time; none for a view that is new almost whole."""
    levels = numpy.stack([shot.levels for shot in shots]).astype(numpy.int16)
    behind = numpy.median(levels, axis=0)
    apart = numpy.abs(levels - behind)
    most_pixels = LARGEST_SHARE_OF_WINDOW * behind.size

    return [_things(view) if (view >= LEAST_LEVELS_APART).sum() <= most_pixels else [] for view in apart]


def _things(difference: numpy.ndarray) -> list[Blob]:
    blobs = [blob for blob in blobs_of(difference, LEAST_LEVELS_APART) if blob.area >= LEAST_AREA_IN_PIXELS]

    return blobs if len(blobs) <= MOST_THINGS else []


def _heading(blob: Blob, seen: list[list[Blob]], moments: list[float]) -> Heading | None:
    """How a thing of the last view got there, followed back from view to view while it is surely the same one."""
    trail = [(moments[-1], blob)]
    for at, things in zip(reversed(moments[:-1]), reversed(seen[:-1]), strict=True):
        before = _same_thing(trail, at, things)
        if before is None:
            break
        trail.append((at, before))

    trail.reverse()
    heading = heading_of([Step(at, *each.center) for at, each in trail])
    if heading is None:
        return None

    way = _squared(heading.way)         # what grows, as a bar does, has its middle go slower than its front
    return heading_of([Step(at, *_front(each, way)) for at, each in trail[-heading.shots:]])


def _same_thing(trail: list[tuple[float, Blob]], at: float, things: list[Blob]) -> Blob | None:
    last_at, last = trail[-1]
    expected = _place_before(trail, at)
    alike = sorted((dist(thing.center, expected), number) for number, thing in enumerate(things) if _is_alike(thing, last))
    if not alike or alike[0][0] > FASTEST_IN_PIXELS * (last_at - at):
        return None
    if len(alike) > 1 and alike[1][0] < CLEARLY_NEARER * alike[0][0]:
        return None

    return things[alike[0][1]]


def _place_before(trail: list[tuple[float, Blob]], at: float) -> tuple[float, float]:
    """Where it was, if it came at the speed of the views already followed."""
    (newest_at, newest), (oldest_at, oldest) = trail[0], trail[-1]
    if newest_at == oldest_at:
        return oldest.center

    share = (oldest_at - at) / (newest_at - oldest_at)
    (new_x, new_y), (old_x, old_y) = newest.center, oldest.center

    return old_x - (new_x - old_x) * share, old_y - (new_y - old_y) * share


def _is_alike(one: Blob, other: Blob) -> bool:
    return max(one.area, other.area) <= MOST_GROWTH * min(one.area, other.area) + LEAST_AREA_IN_PIXELS


def _certainty(followed: _Followed) -> tuple[int, float]:
    return followed.heading.shots, followed.heading.way_done


def _mover(followed: _Followed, shot: Shot) -> Mover:
    left, top, width, height = shot.frame
    across, down = width / shot.levels.shape[1], height / shot.levels.shape[0]
    blob, way = followed.now, _squared(followed.heading.way)
    front, speed = _front(blob, way), followed.heading.speed

    return Mover(front=(left + front[0] * across, top + front[1] * down),
                 size=((blob.right - blob.left) * across, (blob.bottom - blob.top) * down),
                 velocity=(way[0] * speed * across, way[1] * speed * down), at=shot.at,
                 goes_in_steps=followed.heading.goes_in_steps)


def _front(blob: Blob, way: tuple[float, float]) -> tuple[float, float]:
    x, y = blob.center

    return x + way[0] * (blob.right - blob.left) / 2, y + way[1] * (blob.bottom - blob.top) / 2


def _squared(way: tuple[float, float]) -> tuple[float, float]:
    """The way with nothing of the other axis in it, for a thing that goes along one."""
    if abs(way[0]) >= ALONG_AN_AXIS:
        return (1.0 if way[0] > 0 else -1.0), 0.0
    if abs(way[1]) >= ALONG_AN_AXIS:
        return 0.0, (1.0 if way[1] > 0 else -1.0)

    return way


def _points_a_pixel(shot: Shot) -> float:
    return shot.frame[2] / shot.levels.shape[1]


def _is_a_scroll(movers: list[Mover]) -> bool:
    """Whether many things go at one speed: a page or a scene that moves whole."""
    return any(sum(_goes_with(mover, other) for other in movers) >= LEAST_ALIKE_IN_A_SCROLL for mover in movers)


def _goes_with(mover: Mover, other: Mover) -> bool:
    apart = hypot(mover.velocity[0] - other.velocity[0], mover.velocity[1] - other.velocity[1])

    return apart <= SAME_SPEED * mover.speed
