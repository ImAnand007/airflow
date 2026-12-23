from __future__ import annotations

import random
from dataclasses import dataclass, field

import numpy
from PIL import Image, ImageDraw

from runtime.placing.pile import has_room, lands_at, with_shape, without_full_rows
from runtime.placing.placer import Placer, Senses
from runtime.placing.schema import Place, Shape, turned
from runtime.steering.eyes import Eyes
from tests.moving.fakes import Clock
from tests.steering.worlds import Screen

FRAME = (0.0, 0.0, 1324.0, 868.0)
BACK, PANEL, BLACK = (34, 33, 39), (50, 50, 53), (0, 0, 0)
COLORS = ((40, 160, 105), (190, 30, 45), (230, 97, 0), (26, 95, 180), (245, 194, 17), (97, 53, 131), (246, 245, 244))


def shape_of(*rows: str) -> Shape:
    return tuple(tuple(mark == "#" for mark in row) for row in rows)


SHAPES = (shape_of("#..", "###"), shape_of("..#", "###"), shape_of("##", "##"), shape_of(".#.", "###"),
          shape_of("##.", ".##"), shape_of(".##", "##."), shape_of("####"))


@dataclass(frozen=True)
class Kind:
    columns: int = 10
    rows: int = 20
    cell: int = 32                   # points
    rows_a_second: float = 4.0
    key_lag: float = 0.05
    looks: tuple[float, float] = (0.03, 0.06)      # how long a capture takes
    has_ghost: bool = True
    has_lines: bool = True           # a thin line of the ground between two cells
    is_smooth: bool = False          # drawn between two rows
    turns_left: bool = False
    lets_go: bool = True             # with the space bar
    clearing: float = 0.3            # how long full rows shine before they go
    filled_rows: int = 5
    margin: int = 0
    shows_next: bool = True


@dataclass
class Stack:
    """Things of four cells that come down onto a pile, one after the other."""

    kind: Kind
    seed: int
    clock: Clock = field(default_factory=Clock)

    def __post_init__(self) -> None:
        self.chance = random.Random(self.seed)
        self.pile = numpy.zeros((self.kind.rows, self.kind.columns), dtype=bool)
        self.tints = numpy.zeros((self.kind.rows, self.kind.columns), dtype=int)
        for row in range(self.kind.rows - self.kind.filled_rows, self.kind.rows):
            self.pile[row] = [self.chance.random() < 0.7 for _ in range(self.kind.columns)]
            self.pile[row, self.chance.randrange(self.kind.columns)] = False
            self.tints[row] = [self.chance.randrange(len(COLORS)) for _ in range(self.kind.columns)]
        self.is_over, self.rows_gone, self.came = False, 0, 0
        self.keys: list[tuple[float, str]] = []
        self.sent: list[str] = []
        self.landed: list[tuple[Shape, int, int]] = []      # each its shape, column and row
        self.shining_until = 0.0
        self.next = self.chance.randrange(len(SHAPES))
        self.stepped_at = self.clock.now
        self._spawn()

    @property
    def step_in_seconds(self) -> float:
        return 1 / self.kind.rows_a_second

    @property
    def origin(self) -> tuple[int, int]:
        """The top-left corner of the first cell, in points of the window."""
        return (round(FRAME[2]) - self.kind.columns * self.kind.cell) // 2, 160

    def middle_of(self, column: int, width: int) -> float:
        """In points of the window."""
        return self.origin[0] + (column + width / 2) * self.kind.cell

    def press(self, combo: str) -> bool:
        self.go_on(self.clock.now)
        self.sent.append(combo)
        self.keys.append((self.clock.now + self.kind.key_lag, combo))
        self.clock.now += 0.008

        return True

    def capture(self) -> Image.Image:
        seconds = self.chance.uniform(*self.kind.looks)
        self.clock.now += seconds * 0.4
        self.go_on(self.clock.now)
        image = self.draw()
        self.clock.now += seconds * 0.6

        return image

    def go_on(self, now: float) -> None:
        """Let all that happens until a moment happen, in its order."""
        while not self.is_over:
            step = max(self.stepped_at + self.step_in_seconds, self.shining_until)
            key = self.keys[0][0] if self.keys else step + 1
            if min(step, key) > now:
                return
            if key <= step:
                self._answer(self.keys.pop(0)[1], key)
            else:
                self.stepped_at = step
                self._come_down(step)

    def _answer(self, combo: str, now: float) -> None:
        if now < self.shining_until:
            return
        aside = {"left": -1, "right": 1}.get(combo, 0)
        if aside and has_room(self.pile, self.shape, self.column + aside, self.row):
            self.column += aside
        elif combo == "up":
            self._turn()
        elif combo == "down":
            self.stepped_at = now
            self._come_down(now)
        elif combo == "space" and self.kind.lets_go:
            self.row = lands_at(self.pile, self.shape, self.column, self.row)
            self._land(now)

    def _turn(self) -> None:
        shape = turned(self.shape, 3 if self.kind.turns_left else 1)
        size, new = (len(self.shape[0]), len(self.shape)), (len(shape[0]), len(shape))
        column, row = self.column + (size[0] - new[0]) // 2, self.row + (size[1] - new[1]) // 2
        for aside in (0, 1, -1, 2, -2):
            if has_room(self.pile, shape, column + aside, row):
                self.shape, self.column, self.row = shape, column + aside, row
                return

    def _come_down(self, now: float) -> None:
        if has_room(self.pile, self.shape, self.column, self.row + 1):
            self.row += 1
        else:
            self._land(now)

    def _land(self, now: float) -> None:
        self.landed.append((self.shape, self.column, self.row))
        for down, cells in enumerate(self.shape):
            for across, is_taken in enumerate(cells):
                if is_taken and self.row + down >= 0:
                    self.tints[self.row + down, self.column + across] = self.tint
        self.pile = with_shape(self.pile, self.shape, self.column, self.row)
        kept = ~self.pile.all(axis=1)
        gone = int((~kept).sum())
        if gone:
            self.tints = numpy.vstack((numpy.zeros((gone, self.kind.columns), dtype=int), self.tints[kept]))
            self.pile, _ = without_full_rows(self.pile)
            self.shining_until = now + self.kind.clearing
        self.rows_gone += gone
        self.stepped_at = max(now, self.shining_until)
        self._spawn()

    def _spawn(self) -> None:
        self.tint, self.next = self.next, self.chance.randrange(len(SHAPES))
        self.shape = SHAPES[self.tint]
        self.column, self.row = (self.kind.columns - len(self.shape[0])) // 2, 0
        self.came += 1
        self.is_over = not has_room(self.pile, self.shape, self.column, self.row)

    def draw(self) -> Image.Image:
        """The window as it is now."""
        image = Image.new("RGB", (round(FRAME[2]), round(FRAME[3])), BACK)
        pen, size, (left, top) = ImageDraw.Draw(image), self.kind.cell, self.origin
        margin = self.kind.margin
        pen.rectangle((left - margin, top - margin, left + self.kind.columns * size + margin - 1,
                       top + self.kind.rows * size + margin - 1), fill=BLACK)
        for row, column in zip(*numpy.nonzero(self.pile), strict=True):
            self._cell(pen, column, row, COLORS[self.tints[row, column]])
        if self.kind.shows_next:
            self._draw_next(pen)
        if self.is_over or self.clock.now < self.shining_until:
            return image

        color = COLORS[self.tint]
        if self.kind.has_ghost:
            lowest = lands_at(self.pile, self.shape, self.column, self.row)
            self._draw_shape(pen, lowest, tuple(round(level * 0.5) for level in color))
        can_fall = has_room(self.pile, self.shape, self.column, self.row + 1)
        share = min(1.0, (self.clock.now - self.stepped_at) / self.step_in_seconds) if self.kind.is_smooth and can_fall else 0.0
        self._draw_shape(pen, self.row + share, color)

        return image

    def _draw_shape(self, pen: ImageDraw.ImageDraw, row: float, color: tuple[int, ...]) -> None:
        for down, cells in enumerate(self.shape):
            for across, is_taken in enumerate(cells):
                if is_taken:
                    self._cell(pen, self.column + across, row + down, color)

    def _draw_next(self, pen: ImageDraw.ImageDraw) -> None:
        left, top, size = 1140, 160, round(self.kind.cell * 0.6)
        pen.rectangle((left - 20, top - 40, left + 110, top + 90), fill=PANEL)
        pen.rectangle((left - 8, top - 8, left + 98, top + 78), fill=BLACK)
        for down, cells in enumerate(SHAPES[self.next]):
            for across, is_taken in enumerate(cells):
                if is_taken:
                    x, y = left + across * size, top + down * size
                    pen.rectangle((x, y, x + size - 2, y + size - 2), fill=COLORS[self.next])

    def _cell(self, pen: ImageDraw.ImageDraw, column: float, row: float, color: tuple[int, ...]) -> None:
        size, (left, top) = self.kind.cell, self.origin
        edge = 2 if self.kind.has_lines else 1
        x, y = left + int(column) * size, top + round(row * size)
        pen.rectangle((x, y, x + size - edge, y + size - edge), fill=color)


def placed_on(world: Stack, halted=lambda: None) -> tuple[Placer, Eyes]:
    """A placer over a world, with the clock of the world."""
    eyes = Eyes(Screen(world), 42, FRAME, world.clock)

    return Placer(Senses(eyes.look, world.press, world.clock, world.clock.pump, halted, eyes.box_of(FRAME))), eyes


def place_in(world: Stack, eyes: Eyes, column: int, turns: int) -> Place:
    """The place for what comes down now with its left side at a column, read a few points aside."""
    width = len(turned(world.shape, turns)[0])

    return Place(eyes.pixel_of((world.middle_of(column, width) + 5, 0.0))[0], turns, world.shape)
