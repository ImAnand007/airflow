from __future__ import annotations

from dataclasses import dataclass, field

import numpy

from ..moving.blobs import Blob, blobs_of
from .field import Ground, around, commonest, cut, differs
from .schema import WAYS, Look, Point, Way, across, along, moved
from .track import Track

MOST_CHANGES = 60                    # more things than this that change at once are a scene
LEAST_MARKS = 3
LEAST_MARKED_IN_SECONDS = 0.25
LONGEST_MARKED_IN_SECONDS = 1.0      # with no new step, a trail is over
LEAST_PIXELS = 2
RING_IN_PIXELS = 12.0
LARGEST_GAP_IN_PIXELS = 2.0
WHOLE_LEVEL = 255


@dataclass(frozen=True)
class _Mark:
    """Where something was drawn over the ground between two looks."""

    at: float
    left: float
    top: float
    right: float
    bottom: float
    ground: Ground

    @property
    def middle(self) -> Point:
        return (self.left + self.right) / 2, (self.top + self.bottom) / 2

    def edge(self, way: Way) -> float:
        """How far along a way it gets."""
        return max(along((self.left, self.top), way), along((self.right, self.bottom), way))

    def width(self, way: Way) -> float:
        """How wide it is, across a way."""
        return self.bottom - self.top if way[0] else self.right - self.left


@dataclass
class _Trail:
    way: Way | None
    marks: list[_Mark] = field(default_factory=list)


class Finder:
    def __init__(self) -> None:
        """Find what goes along an axis by itself, from what each look shows drawn anew over the ground."""
        self._last: Look | None = None
        self._trails: list[_Trail] = []

    def see(self, look: Look) -> None:
        """Take in one more look."""
        last, self._last = self._last, look
        if last is None:
            return

        self._trails = [each for each in self._trails if look.at - each.marks[-1].at <= LONGEST_MARKED_IN_SECONDS]
        for mark in _marks(last, look):
            self._continue(mark)

    def found(self) -> list[tuple[Track, Ground]]:
        """What moves, with what it goes over, the one that was followed for longest first."""
        told = [each for each in self._trails if len(each.marks) >= LEAST_MARKS and each.way is not None
                and each.marks[-1].at - each.marks[0].at >= LEAST_MARKED_IN_SECONDS]

        return [_track(each, each.way) for each in sorted(told, key=lambda each: len(each.marks), reverse=True)]

    def _continue(self, mark: _Mark) -> None:
        for trail in self._trails:
            way = _way_between(trail.marks[-1], mark)
            if way is None:
                continue
            if trail.way not in (None, way):
                trail.marks = trail.marks[-1:]           # it turned: its speed is told from here on
            trail.way = way
            trail.marks.append(mark)
            return

        self._trails.append(_Trail(None, [mark]))


def _marks(before: Look, now: Look) -> list[_Mark]:
    changed = differs(before.colors, now.colors)
    blobs = blobs_of(changed.astype(numpy.int16) * WHOLE_LEVEL, WHOLE_LEVEL)
    if len(blobs) > MOST_CHANGES:
        return []

    marks = [_mark(blob, before, now) for blob in blobs if blob.area >= LEAST_PIXELS]

    return [mark for mark in marks if mark is not None]


def _mark(blob: Blob, before: Look, now: Look) -> _Mark | None:
    """What was drawn in a place that changed: the ground is the one of its two colors that there is more of around it."""
    box = blob.left, blob.top, blob.right, blob.bottom
    was, shows = cut(before.colors, box), cut(now.colors, box)
    ring = cut(now.colors, around(blob.center, (blob.right - blob.left) / 2 + RING_IN_PIXELS,
                                  (blob.bottom - blob.top) / 2 + RING_IN_PIXELS))
    ground = Ground(max((commonest(was), commonest(shows)), key=lambda color: int((~differs(ring, color)).sum())))
    rows, columns = numpy.nonzero(ground.covers(shows) & ~ground.covers(was))
    if len(rows) < LEAST_PIXELS:
        return None

    left, top = round(blob.left), round(blob.top)

    return _Mark(now.at, left + float(columns.min()), top + float(rows.min()),
                 left + float(columns.max()) + 1, top + float(rows.max()) + 1, ground)


def _way_between(one: _Mark, other: _Mark) -> Way | None:
    """The way from a mark to one that begins where it ends, None when they are not of one thing."""
    for way in WAYS:
        gap = -other.edge((-way[0], -way[1])) - one.edge(way)
        aside = abs(across(one.middle, way) - across(other.middle, way))
        if abs(gap) <= LARGEST_GAP_IN_PIXELS and aside <= max(one.width(way), other.width(way)) / 2:
            return way

    return None


def _track(trail: _Trail, way: Way) -> tuple[Track, Ground]:
    first, last = trail.marks[0], trail.marks[-1]
    width = float(numpy.median([mark.width(way) for mark in trail.marks[1:]]))
    speed = (last.edge(way) - first.edge(way)) / (last.at - first.at)
    middle = moved(last.middle, way, last.edge(way) - width / 2 - along(last.middle, way))

    return Track(middle, way, width, speed, last.at), last.ground
