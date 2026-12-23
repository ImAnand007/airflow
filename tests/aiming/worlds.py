from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field
from math import cos, radians, sin

import numpy
from PIL import Image, ImageDraw

from runtime.aiming.aimer import Aimer
from runtime.steering.eyes import Eyes
from runtime.steering.pilot import Senses
from tests.moving.fakes import Clock
from tests.steering.worlds import Screen

FRAME = (0.0, 0.0, 1324.0, 868.0)
MIDDLE = (660.0, 750.0)
RADIUS = 24                          # points
COLUMNS, TOP, ROW = 8, 180, 42       # of what hangs: how many side by side, where the first row is, how far apart rows are
LEFT = MIDDLE[0] - COLUMNS * RADIUS
LOWEST = 600                         # what hangs further down ends it
COLORS = ((230, 97, 20), (214, 40, 60), (240, 214, 40), (40, 200, 90), (60, 70, 220), (170, 60, 210))
FLIGHT = 900.0                       # points a second
Cell = tuple[int, int]               # its place in a row, and the row


@dataclass(frozen=True)
class Kind:
    degrees_a_key: float = 4.0
    uneven: float = 0.4              # how much more or less a key may turn it, as a share
    key_lag: float = 0.05
    looks: tuple[float, float] = (0.03, 0.06)
    reach: float = 80.0              # points from the middle to the tip
    furthest: float = 80.0           # degrees to each side
    is_textured: bool = True
    has_company: bool = True         # something else that changes with every key
    turns_other_way: bool = False
    goes_after: float = 1000.0       # seconds, by itself
    has_message: bool = False        # that comes and goes over the drawing before it goes by itself
    has_figures: bool = False        # pale round ones behind what hangs, and bright ones on what is above it
    needs_a_click: bool = False      # before it takes keys
    trigger: tuple[str, ...] = ("up", "space")


@dataclass
class Launcher:
    """A pointer that turns a little with each key, over a drawing that stays."""

    kind: Kind
    seed: int
    clock: Clock = field(default_factory=Clock)
    heading: float = 0.0

    def __post_init__(self) -> None:
        self.chance = random.Random(self.seed)
        self.keys: list[tuple[float, str]] = []
        self.sent: list[str] = []
        self.clicks = 0
        self.pose = 0
        self.held = COLORS[2]
        self.behind = self._drawn_behind()

    def press(self, combo: str) -> bool:
        """Take a key, as the drawing does once it has the keyboard."""
        self.sent.append(combo)
        if self.kind.needs_a_click and not self.clicks:
            return True
        self.keys.append((self.clock.now + self.kind.key_lag, combo))
        self.clock.now += 0.008

        return True

    def capture(self) -> Image.Image:
        seconds = self.chance.uniform(*self.kind.looks)
        self.clock.now += seconds * 0.4
        while self.keys and self.keys[0][0] <= self.clock.now:
            self._answer(self.keys.pop(0)[1])
        image = self.draw()
        self.clock.now += seconds * 0.6

        return image

    def heading_to(self, x: float, y: float) -> float:
        """The heading that points to a point of the window."""
        return float(numpy.degrees(numpy.arctan2(x - MIDDLE[0], MIDDLE[1] - y)))

    def _answer(self, combo: str) -> None:
        self._turn(combo)

    def _turn(self, combo: str) -> None:
        if combo not in ("left", "right"):
            return
        side = {"left": -1, "right": 1}[combo] * (-1 if self.kind.turns_other_way else 1)
        step = self.kind.degrees_a_key * self.chance.uniform(1 - self.kind.uneven, 1 + self.kind.uneven)
        self.heading = max(-self.kind.furthest, min(self.kind.furthest, self.heading + side * step))
        self.pose += 1

    def _drawn_behind(self) -> Image.Image:
        if not self.kind.is_textured:
            return Image.new("RGB", (round(FRAME[2]), round(FRAME[3])), (20, 24, 40))

        noise = numpy.random.default_rng(self.seed)
        small = noise.integers(90, 230, (19, 25, 3), dtype=numpy.uint8)

        return Image.fromarray(small).resize((round(FRAME[2]), round(FRAME[3])), Image.Resampling.BICUBIC)

    def draw(self) -> Image.Image:
        """The window as it is now."""
        image = self.behind.copy()
        pen, reach = ImageDraw.Draw(image), self.kind.reach
        self._part(pen, ((-22, 34), (22, 34), (24, 0), (-24, 0)), (120, 84, 10))
        self._part(pen, ((-4, 0), (4, 0), (4, -reach + 14), (-4, -reach + 14)), (90, 50, 30))
        self._part(pen, ((-10, -reach + 18), (10, -reach + 18), (0, -reach)), (70, 30, 10))
        _ball(pen, MIDDLE, self.held)
        if self.kind.has_company:
            up = 10 * (self.pose % 3)
            pen.ellipse((MIDDLE[0] + 250, 760 - up, MIDDLE[0] + 310, 840 - up), fill=(60, 10, 60))

        return image

    def _part(self, pen: ImageDraw.ImageDraw, corners: tuple[tuple[float, float], ...], color: tuple[int, int, int]) -> None:
        across, along = cos(radians(self.heading)), sin(radians(self.heading))
        pen.polygon([(MIDDLE[0] + x * across - y * along, MIDDLE[1] + x * along + y * across) for x, y in corners],
                    fill=color, outline=(0, 0, 0))


def _ball(pen: ImageDraw.ImageDraw, middle: tuple[float, float], color: tuple[int, int, int]) -> None:
    (x, y), reach = middle, RADIUS - 1
    pen.ellipse((x - reach, y - reach, x + reach, y + reach), fill=color, outline=(0, 0, 0), width=2)
    pen.ellipse((x - 12, y - 16, x - 2, y - 8), fill=tuple(min(255, level + 90) for level in color))


class Hanging(Launcher):
    """A launcher under things of some colors that hang from the top: three of one color that touch go, and what hung there."""

    def __init__(self, kind: Kind, seed: int, clock: Clock | None = None, rows: int = 3) -> None:
        super().__init__(kind, seed, clock or Clock())
        self.down, self.shots, self.is_over = 0, 0, False
        self.held_since = self.clock.now
        self.flying: tuple[float, list[tuple[float, float]], tuple[int, int, int]] | None = None    # since when, its way
        self.hung: dict[Cell, tuple[int, int, int]] = {}
        for row in range(rows):
            for place in range(COLUMNS - row % 2):
                self.hung[place, row] = self.hung.get((place - 1, row), None) if place % 2 else self.chance.choice(COLORS[:5])
        self.held, self.next = self._color(), self._color()

    @property
    def is_clear(self) -> bool:
        """Whether nothing hangs any more."""
        return not self.hung

    def middle_of(self, cell: Cell) -> tuple[float, float]:
        """In points of the window."""
        place, row = cell

        return LEFT + RADIUS * (1 + 2 * place + row % 2), TOP + RADIUS + ROW * (row + self.down)

    def draw(self) -> Image.Image:
        """The window as it is now."""
        image = super().draw()
        pen = ImageDraw.Draw(image)
        for x in (LEFT - 14, LEFT + 2 * COLUMNS * RADIUS):
            pen.rectangle((x, 100, x + 13, 700), fill=(90, 50, 20), outline=(20, 10, 0))
        pen.rectangle((LEFT, TOP - 12 + ROW * self.down, LEFT + 2 * COLUMNS * RADIUS, TOP + ROW * self.down - 2), fill=(90, 50, 20))
        if self.kind.has_figures:
            self._draw_figures(pen, TOP - 12 + ROW * self.down)
        for cell, color in self.hung.items():
            _ball(pen, self.middle_of(cell), color)
        _ball(pen, (MIDDLE[0], MIDDLE[1] + 80), self.next)
        if self.flying is not None:
            since, way, color = self.flying
            _ball(pen, way[min(len(way) - 1, int((self.clock.now - since) * FLIGHT))], color)

        waited = self.clock.now - self.held_since
        if self.kind.has_message and waited > 0.6 * self.kind.goes_after and int(waited / 0.4) % 2 == 0:
            pen.rectangle((LEFT + 20, 520, LEFT + 2 * COLUMNS * RADIUS, 670), fill=(150, 90, 30), outline=(250, 250, 250), width=8)

        return image

    def _draw_figures(self, pen: ImageDraw.ImageDraw, top: float) -> None:
        for number, (across, y) in enumerate(((60, 260), (130, 330), (210, 300), (300, 390), (350, 280), (90, 450), (250, 480))):
            pale = tuple(round(0.3 * level + 0.7 * 175) for level in COLORS[number % len(COLORS)])
            pen.ellipse((LEFT + across - RADIUS, y - RADIUS, LEFT + across + RADIUS, y + RADIUS), fill=pale,
                        outline=tuple(level - 45 for level in pale), width=2)
        for across in (80, 300):
            pen.rectangle((LEFT + across - 40, 104, LEFT + across + 40, top), fill=(60, 60, 60))
            _ball(pen, (LEFT + across, top - 34), COLORS[across % 5])

    def _color(self) -> tuple[int, int, int]:
        return self.chance.choice(sorted(set(self.hung.values()))) if self.hung else COLORS[0]

    def _answer(self, combo: str) -> None:
        if combo not in self.kind.trigger:
            self._turn(combo)
        elif not self.is_over and self.hung and self.flying is None:
            self.flying = self.clock.now, self._way(), self.held
            self.held, self.next, self.held_since = self.next, self._color(), self.clock.now

    def capture(self) -> Image.Image:
        if self.clock.now - self.held_since > self.kind.goes_after and self.flying is None and self.hung and not self.is_over:
            self._answer(self.kind.trigger[0])
        if self.flying is not None and self.clock.now >= self.flying[0] + len(self.flying[1]) / FLIGHT:
            _, way, color = self.flying
            self.flying = None
            self._land(way[-1], color)

        return super().capture()

    def _land(self, place: tuple[float, float], color: tuple[int, int, int]) -> None:
        cell = self._nearest_free(*place)
        self.hung[cell] = color
        group = self._touching({cell}, lambda other: self.hung[other] == color)
        if len(group) >= 3:
            for each in group:
                del self.hung[each]
            held = self._touching({other for other in self.hung if other[1] == 0}, lambda _: True)
            self.hung = {other: color for other, color in self.hung.items() if other in held}
        self.shots += 1
        self.down += self.shots % 8 == 0
        self.is_over = any(self.middle_of(other)[1] > LOWEST for other in self.hung)

    def _way(self) -> list[tuple[float, float]]:
        (x, y), way = MIDDLE, [MIDDLE]
        right, down = sin(radians(self.heading)), -cos(radians(self.heading))
        while y > TOP + RADIUS + ROW * self.down and not self._hits(x, y):
            x, y = x + right, y + down
            if x < LEFT + RADIUS or x > LEFT + (2 * COLUMNS - 1) * RADIUS:
                right = -right
            way.append((x, y))

        return way

    def _nearest_free(self, x: float, y: float) -> Cell:
        free = [(place, row) for row in range(14) for place in range(COLUMNS - row % 2) if (place, row) not in self.hung]

        return min(free, key=lambda cell: (self.middle_of(cell)[0] - x) ** 2 + (self.middle_of(cell)[1] - y) ** 2)

    def _hits(self, x: float, y: float) -> bool:
        return any((at_x - x) ** 2 + (at_y - y) ** 2 < (1.8 * RADIUS) ** 2 for at_x, at_y in map(self.middle_of, self.hung))

    def _touching(self, begin: set[Cell], belongs: Callable[[Cell], bool]) -> set[Cell]:
        waiting, found = list(begin), set()
        while waiting:
            cell = waiting.pop()
            if cell in found or cell not in self.hung or not belongs(cell):
                continue
            found.add(cell)
            x, y = self.middle_of(cell)
            waiting += [other for other in self.hung if 0 < (self.middle_of(other)[0] - x) ** 2
                        + (self.middle_of(other)[1] - y) ** 2 < (2.3 * RADIUS) ** 2]

        return found


def aimer_for(world: Launcher, halted=lambda: None) -> tuple[Aimer, Eyes]:
    """An aimer over a world, with the clock of the world."""
    eyes = Eyes(Screen(world), 42, FRAME, world.clock)

    return Aimer(Senses(eyes.look, world.press, world.clock, world.clock.pump, halted, eyes.box_of(FRAME))), eyes
