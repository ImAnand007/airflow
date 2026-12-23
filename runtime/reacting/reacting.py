from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from math import ceil, floor
from typing import TYPE_CHECKING

import numpy

from .. import ground
from ..steering.guard import Guard
from ..steering.limits import POINTS_A_PIXEL
from .enums import Outcome
from .hitter import Hitter
from .likeness import Likeness, likeness_at
from .limits import HALF_SURFACE_IN_POINTS, MOST_LOOKS_MISSED
from .order import Order
from .scene import Scene
from .schema import Ended, Senses
from .turning import Turning

if TYPE_CHECKING:
    from ..look import Picture
    from ..perception.schema import Region
    from ..steering.eyes import Eyes
    from ..steering.schema import Look, Point
    from ..steering.steering import Surface


@dataclass(frozen=True)
class Hand:
    click: Callable[[Point], bool]           # at a point of the screen
    may_click: Callable[[Point], bool]


@dataclass(frozen=True)
class Task:
    order: Order
    place: Point                     # the example, or the point to click, on the screen
    area: Region                     # where things may come, on the screen
    point: tuple[int, int]           # the same place in the picture


@dataclass
class Reacting:
    """Clicks what shows up in the window of a request with no model in between."""

    stopped: Callable[[], bool]
    rest: Callable[[float], None]
    picture: Picture | None = None           # what the planner saw, for an example that has gone by now

    def hit(self, hand: Hand, surface: Surface, task: Task) -> Ended:
        """Run what a line asks for until it is done, nothing comes any more or it is stopped."""
        eyes = replace(surface.eyes, frame=_area_of(task, surface.eyes.frame))
        guard = Guard(self.stopped, surface.window.is_still, eyes.clock)
        scene = Scene(eyes.look, Guard(self.stopped, surface.window.holds, eyes.clock).now)

        def halted() -> Outcome | None:
            ended = scene.ended or guard()
            return Outcome[ended.name] if ended is not None else None

        def click(pixel: Point) -> bool:
            place = task.place if task.order.color else eyes.place_of(pixel)
            scene.clicked()

            return ground.inside(eyes.frame, place) and hand.click(place)     # what moves may be out of it by then

        def may_click(pixel: Point) -> bool:
            return hand.may_click(eyes.place_of(pixel))

        take = eyes.look if task.order.color else scene.look        # a surface that turns a color is all drawn anew
        senses = Senses(take, click, may_click, eyes.clock, self.rest, halted)
        if task.order.color:
            return Turning(senses, task.order.color, task.order.times).run()

        look = next(filter(None, (scene.look() for _ in range(MOST_LOOKS_MISSED))), None)
        if look is None:
            return Ended(Outcome.UNSEEN)

        likeness = self._likeness(look, eyes, task)

        return Hitter(senses, likeness, task.order.times).run(look) if likeness is not None else Ended(Outcome.ALIKE)

    def _likeness(self, look: Look, eyes: Eyes, task: Task) -> Likeness | None:
        """How the example is drawn: as it is now, or as in the picture when that is not there any more."""
        now, before = likeness_at(look.colors, eyes.pixel_of(task.place)), self._pictured(task.point)
        if now is None or before is not None and not now.is_like(before):
            return before

        return now

    def _pictured(self, point: tuple[int, int]) -> Likeness | None:
        image = self.picture.image() if self.picture is not None else None
        if image is None:
            return None

        size = round(self.picture.width / POINTS_A_PIXEL), round(self.picture.height / POINTS_A_PIXEL)
        colors = numpy.asarray(image.resize(size), dtype=numpy.int16)

        return likeness_at(colors, (point[0] / POINTS_A_PIXEL, point[1] / POINTS_A_PIXEL))


def _area_of(task: Task, window: Region) -> Region:
    """The part of the window to look at, in whole points: around one surface, or all of where things may come."""
    (x, y), half = task.place, HALF_SURFACE_IN_POINTS
    left, top, width, height = (x - half, y - half, 2 * half, 2 * half) if task.order.color else task.area
    first = ceil(max(left, window[0])), ceil(max(top, window[1]))
    last = floor(min(left + width, window[0] + window[2])), floor(min(top + height, window[1] + window[3]))
    area = float(first[0]), float(first[1]), float(last[0] - first[0]), float(last[1] - first[1])

    return area if ground.is_frame(area) else window
