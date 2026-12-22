from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass, field

from PIL import Image, ImageDraw

from runtime.steering.enums import Outcome
from runtime.steering.eyes import Eyes
from runtime.steering.pilot import Pilot, Senses
from runtime.steering.schema import WAYS
from tests.moving.fakes import Clock

FRAME = (100.0, 50.0, 1000.0, 700.0)
ARENA = (120, 100, 840, 520)         # in points of the window
WAY_OF = {name: way for way, name in WAYS.items()}
BLACK, GRAY, RED, GREEN = (0, 0, 0), (150, 150, 150), (255, 0, 0), (0, 255, 0)
Cell = tuple[int, int]


@dataclass(frozen=True)
class Kind:
    cell: int = 8                    # points
    speed: float = 120.0             # points a second
    key_lag: float = 0.03
    looks: tuple[float, float] = (0.03, 0.06)      # how long a capture takes
    grows_by: int = 3
    length: int = 5
    target_cells: int = 1
    has_blocks: bool = True
    is_smooth: bool = False          # drawn between two cells


@dataclass
class Crawler:
    """A thing that goes from cell to cell by itself, turns with the arrow keys and dies on what it touches."""

    kind: Kind
    seed: int
    clock: Clock = field(default_factory=Clock)

    def __post_init__(self) -> None:
        self.chance = random.Random(self.seed)
        cell = self.kind.cell
        self.columns, self.rows = ARENA[2] // cell, ARENA[3] // cell
        self.blocks = self._blocks() if self.kind.has_blocks else set()
        self.way = self.chance.choice(list(WAYS))
        self.body = self._body()
        self.owed, self.is_dead, self.eaten = 0, False, 0
        self.stepped_at = self.clock.now
        self.keys: deque[tuple[float, str]] = deque()
        self.sent: list[str] = []
        self.target = self._free()

    @property
    def step_in_seconds(self) -> float:
        return self.kind.cell / self.kind.speed

    def press(self, combo: str) -> bool:
        self._go_on(self.clock.now)
        self.sent.append(combo)
        self.keys.append((self.clock.now + self.kind.key_lag, combo))
        self.clock.now += 0.008

        return True

    def center_of(self, cell: Cell) -> tuple[float, float]:
        """In points of the window."""
        size = self.kind.cell

        return ARENA[0] + (cell[0] + 0.5) * size, ARENA[1] + (cell[1] + 0.5) * size

    def capture(self) -> Image.Image:
        seconds = self.chance.uniform(*self.kind.looks)
        self.clock.now += seconds * 0.4
        self._go_on(self.clock.now)
        image = self.draw()
        self.clock.now += seconds * 0.6

        return image

    def draw(self) -> Image.Image:
        image = Image.new("RGB", (round(FRAME[2]), round(FRAME[3])), (34, 33, 39))
        pen, size = ImageDraw.Draw(image), self.kind.cell
        left, top, width, height = ARENA
        pen.rectangle((left - 6, top - 6, left + width + 5, top + height + 5), fill=BLACK)
        pen.rectangle((left - 5, top - 5, left + width + 4, top + height + 4), outline=GRAY, width=3)
        for x, y in self.blocks:
            pen.rectangle((left + x * size, top + y * size, left + (x + 1) * size - 1, top + (y + 1) * size - 1), fill=GRAY)
        x, y = self.center_of(self.target)
        reach = self.kind.target_cells * size / 2 - 1
        pen.ellipse((x - reach, y - reach, x + reach, y + reach), fill=GREEN)
        for cell in self.body:
            self._dot(pen, self.center_of(cell))
        if self.kind.is_smooth and not self.is_dead:
            share = (self.clock.now - self.stepped_at) / self.step_in_seconds
            x, y = self.center_of(self.body[0])
            self._dot(pen, (x + (share - 1) * size * self.way[0], y + (share - 1) * size * self.way[1]))

        return image

    def _dot(self, pen: ImageDraw.ImageDraw, place: tuple[float, float]) -> None:
        reach = self.kind.cell / 2 - 0.5
        pen.rectangle((place[0] - reach, place[1] - reach, place[0] + reach, place[1] + reach), fill=RED)

    def _go_on(self, now: float) -> None:
        while not self.is_dead and self.stepped_at + self.step_in_seconds <= now:
            self.stepped_at += self.step_in_seconds
            while self.keys and self.keys[0][0] <= self.stepped_at:
                way = WAY_OF[self.keys.popleft()[1]]
                if way != (-self.way[0], -self.way[1]):
                    self.way = way
            self._step()

    def _step(self) -> None:
        head = self.body[0][0] + self.way[0], self.body[0][1] + self.way[1]
        if not self._is_inside(head) or head in self.blocks or head in list(self.body)[:-1]:
            self.is_dead = True
            return

        self.body.appendleft(head)
        if self.owed:
            self.owed -= 1
        else:
            self.body.pop()
        reach = self.kind.target_cells // 2
        if max(abs(head[0] - self.target[0]), abs(head[1] - self.target[1])) <= reach:
            self.eaten, self.owed = self.eaten + 1, self.owed + self.kind.grows_by
            self.target = self._free()

    def _is_inside(self, cell: Cell) -> bool:
        return 0 <= cell[0] < self.columns and 0 <= cell[1] < self.rows

    def _blocks(self) -> set[Cell]:
        """A few walls inside, along both axes."""
        found: set[Cell] = set()
        for _ in range(5):
            x, y = self.chance.randrange(4, self.columns - 4), self.chance.randrange(4, self.rows - 4)
            right, down = self.chance.choice(((1, 0), (0, 1)))
            found |= {(x + right * n, y + down * n) for n in range(120 // self.kind.cell)}

        return {cell for cell in found if self._is_inside(cell)}

    def _free(self) -> Cell:
        while True:
            cell = self.chance.randrange(1, self.columns - 1), self.chance.randrange(1, self.rows - 1)
            near = {(cell[0] + x, cell[1] + y) for x in (-1, 0, 1) for y in (-1, 0, 1)}
            if not near & (self.blocks | set(self.body)):
                return cell

    def _body(self) -> deque[Cell]:
        run = round(200 / self.kind.cell)            # free cells ahead, as it is found on its way
        while True:
            head = self.chance.randrange(self.columns), self.chance.randrange(self.rows)
            cells = [(head[0] + self.way[0] * n, head[1] + self.way[1] * n) for n in range(-self.kind.length, run)]
            if all(self._is_inside(cell) and cell not in self.blocks for cell in cells):
                return deque(reversed(cells[1:self.kind.length + 1]))


class Screen:
    """The capture of a verified window, over a world."""

    def __init__(self, world: Crawler) -> None:
        self.world, self.image = world, None

    def capture_part(self, number: int, part: tuple[float, ...]) -> Screen:
        self.image = self.world.capture()
        self.pixels = self
        return self

    def pointer_fitted_picture(self, image: Image.Image, frame: list[float], size: tuple[int, int]) -> Image.Image:
        return image.resize(size, Image.Resampling.BOX)


def piloted(world: Crawler, halted=lambda: None) -> tuple[Pilot, Eyes]:
    """A pilot over a world, with the clock of the world."""
    eyes = Eyes(Screen(world), 42, FRAME, world.clock)
    senses = Senses(eyes.look, world.press, world.clock, world.clock.pump, halted,
                    eyes.box_of(FRAME))

    return Pilot(senses), eyes


@dataclass
class Tally:
    tried: int = 0
    reached: int = 0
    died: int = 0
    died_after: int = 0
    lies: int = 0
    outcomes: list[Outcome] = field(default_factory=list)


def play(kind: Kind, seed: int, targets: int, thinking: float, tally: Tally, misread: float = 4.0) -> Crawler:
    """Steer to some targets one after the other, with the time a planner takes in between."""
    world = Crawler(kind, seed)
    pilot, eyes = piloted(world)
    for _ in range(targets):
        x, y = world.center_of(world.target)
        x, y = x + world.chance.uniform(-misread, misread), y + world.chance.uniform(-misread, misread)
        eaten = world.eaten
        ended = pilot.take_to(eyes.pixel_of((FRAME[0] + x, FRAME[1] + y)))
        tally.tried += 1
        tally.outcomes.append(ended.outcome)
        tally.reached += world.eaten > eaten
        tally.lies += (world.eaten > eaten) != (ended.outcome is Outcome.REACHED)
        if world.is_dead:
            tally.died += 1
            break
        pilot.keep(thinking)
        if world.is_dead:
            tally.died_after += 1
            break

    return world
