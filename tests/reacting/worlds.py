from __future__ import annotations

import random
from dataclasses import dataclass, field

from PIL import Image, ImageDraw

from runtime.reacting.hitter import Hitter
from runtime.reacting.likeness import likeness_at
from runtime.reacting.schema import Ended, Senses
from runtime.steering.eyes import Eyes
from tests.moving.fakes import Clock

FRAME = (100.0, 50.0, 900.0, 600.0)
GROUND, DARKER = (43, 135, 209), (20, 60, 110)
COLOR, OTHER, LIGHTER = (250, 240, 230), (240, 170, 40), (255, 255, 255)
SECONDS_TO_CLICK = 0.024             # the button is held for most of it, and nothing is looked at meanwhile
TITLE = (40, 24)
STILL_ONES = ((60, 90), (840, 90), (60, 540), (840, 540))
WORDS = "what is written on a page in the same color " * 4


@dataclass(frozen=True)
class Kind:
    size: float = 50.0               # points
    speed: float = 0.0               # points a second
    fades_in: float = 0.0            # seconds
    fades_out: float = 0.0           # after a click
    grows_in: float = 0.0
    lives: float | None = None       # seconds, until it goes by itself
    every: float | None = None       # one comes this often; the next one right after a hit when left out
    distractors: int = 0             # of another color, and of its color in another size
    looks: tuple[float, float] = (0.03, 0.06)
    answers_after: float = 0.02      # the window, to a click
    under_the_pointer: bool = False  # every third comes where the one before was, and lights up there
    stays: bool = False              # after a click
    is_ring: bool = False
    rings: int = 0                   # of its color and of another one by turns, its color outside
    still_ones: int = 0              # that look like the others and answer to no click
    lines_of_text: int = 0           # of its color, under where things come
    is_shaded: bool = False          # the ground goes from one color to a darker one


@dataclass(eq=False)
class Target:
    place: tuple[float, float]
    way: tuple[float, float]
    born: float
    hit: float | None = None


@dataclass
class Gallery:
    """A window in which things come, go and are clicked."""

    kind: Kind
    seed: int
    clock: Clock = field(default_factory=Clock)

    def __post_init__(self) -> None:
        self.chance = random.Random(self.seed)
        self.targets: list[Target] = []
        self.hits = self.wrong = self.expired = self.shown = 0
        self.delays: list[float] = []
        self.clicks: list[tuple[float, float]] = []
        self.pointer = (0.0, 0.0)
        self.due: float | None = self.clock.now
        self.others = [(self.chance.uniform(80, 820), self.chance.uniform(100, 520), self.chance.choice((OTHER, COLOR)))
                       for _ in range(self.kind.distractors)]
        size = round(FRAME[2]), round(FRAME[3])
        self.ground = Image.new("RGB", size, GROUND)
        if self.kind.is_shaded:
            self.ground.paste(DARKER, mask=Image.linear_gradient("L").resize(size))
        self._write()
        self._go_on(self.clock.now)

    def _write(self) -> None:
        pen = ImageDraw.Draw(self.ground)
        for number in range(self.kind.lines_of_text):
            pen.text((10, 500 + 14 * number), WORDS, fill=COLOR)

    def _go_on(self, now: float) -> None:
        kind = self.kind
        for target in list(self.targets):
            if target.hit is not None and not kind.stays and now >= target.hit + kind.answers_after + kind.fades_out:
                self.targets.remove(target)
            elif target.hit is None and kind.lives is not None and now >= target.born + kind.lives:
                self.targets.remove(target)
                self.expired += 1
                if kind.every is None:
                    self.due = target.born + kind.lives
        while self.due is not None and now >= self.due:
            self._show(self.due)
            self.due = self.due + kind.every if kind.every else None

    def _show(self, at: float) -> None:
        angle = self.chance.choice(((1, 0), (0, 1), (0.6, 0.8), (-0.8, 0.6)))
        place = self.chance.uniform(150, 750), self.chance.uniform(150, 450)
        if self.kind.under_the_pointer and self.shown % 3 == 2:
            place = self.clicks[-1]
        self.targets.append(Target(place, (angle[0] * self.kind.speed, angle[1] * self.kind.speed), at))
        self.shown += 1

    def place_of(self, target: Target, now: float) -> tuple[float, float]:
        """In points of the window; it turns back at the edges."""
        until = min(now, target.hit) if target.hit is not None else now
        reach, found = self.kind.size / 2, []
        for start, speed, length in zip(target.place, target.way, FRAME[2:], strict=True):
            span = length - 2 * reach
            gone = (start - reach + speed * (until - target.born)) % (2 * span)
            found.append(reach + (gone if gone <= span else 2 * span - gone))

        return found[0], found[1]

    def click(self, x: float, y: float) -> bool:
        """At a point of the screen."""
        self.clock.now += 0.002
        now = self.clock.now
        self._go_on(now)
        spot = x - FRAME[0], y - FRAME[1]
        self.clicks.append(spot)
        self.pointer = spot
        target = next((each for each in self.targets if each.hit is None and self._covers(each, spot, now)), None)
        if target is None:
            self.wrong += 1
        else:
            target.hit = now
            self.hits += 1
            self.delays.append(now - target.born)
            if self.kind.every is None and not self.kind.stays:
                self.due = now + self.kind.answers_after
        self.clock.now += SECONDS_TO_CLICK

        return True

    def _covers(self, target: Target, spot: tuple[float, float], now: float) -> bool:
        x, y = self.place_of(target, now)

        return (x - spot[0]) ** 2 + (y - spot[1]) ** 2 <= (self.kind.size / 2) ** 2

    def capture(self) -> Image.Image:
        seconds = self.chance.uniform(*self.kind.looks)
        self.clock.now += seconds * 0.4
        self._go_on(self.clock.now)
        image = self.draw()
        self.clock.now += seconds * 0.6

        return image

    def draw(self) -> Image.Image:
        image = self.ground.copy()
        pen, now = ImageDraw.Draw(image), self.clock.now
        pen.text(TITLE, f"Remaining {40 - self.hits}", fill=COLOR)
        for x, y, color in self.others:
            half = 16 if color == OTHER else 8
            pen.rectangle((x - half, y - half, x + half, y + half), fill=color)
        for x, y in STILL_ONES[:self.kind.still_ones]:
            self._draw_at(pen, (x, y), self.kind.size / 2, COLOR)
        for target in self.targets:
            self._draw(pen, target, now)

        return image

    def _draw(self, pen: ImageDraw.ImageDraw, target: Target, now: float) -> None:
        kind, (x, y) = self.kind, self.place_of(target, now)
        age, reach = now - target.born, self.kind.size / 2
        strength = min(1.0, age / kind.fades_in) if kind.fades_in else 1.0
        reach *= min(1.0, 0.1 + age / kind.grows_in) if kind.grows_in else 1.0
        if target.hit is not None and kind.fades_out:
            strength = 1.0 - min(1.0, max(0.0, now - target.hit - kind.answers_after) / kind.fades_out)
        is_pointed_at = kind.under_the_pointer and self._covers(target, self.pointer, now)
        full = LIGHTER if is_pointed_at else COLOR
        color = tuple(round(below + (level - below) * strength) for below, level in zip(GROUND, full, strict=True))
        self._draw_at(pen, (x, y), reach, color)

    def _draw_at(self, pen: ImageDraw.ImageDraw, place: tuple[float, float], reach: float,
                 color: tuple[int, int, int]) -> None:
        shares = [1 - number / self.kind.rings for number in range(self.kind.rings)] or [1.0]
        drawn = [(share, OTHER if number % 2 else color) for number, share in enumerate(shares)]
        drawn += [(0.6, GROUND), (0.3, color)] if self.kind.is_ring else []
        for share, fill in drawn:
            half = reach * share
            pen.ellipse((place[0] - half, place[1] - half, place[0] + half, place[1] + half), fill=fill)


class Screen:
    """The capture of a verified window, over a gallery."""

    def __init__(self, world: Gallery) -> None:
        self.world, self.image = world, None

    def capture_part(self, number: int, part: tuple[float, ...]) -> Screen:
        self.image, self.pixels = self.world.capture(), self

        return self

    def pointer_fitted_picture(self, image: Image.Image, frame: list[float], size: tuple[int, int]) -> Image.Image:
        return image.resize(size, Image.Resampling.BOX)


def senses_of(world: Gallery) -> tuple[Senses, Eyes]:
    """Eyes and a hand over a gallery, with the clock of the gallery."""
    eyes = Eyes(Screen(world), 42, FRAME, world.clock)

    return Senses(eyes.look, lambda pixel: world.click(*eyes.place_of(pixel)), lambda pixel: True, world.clock,
                  world.clock.pump, lambda: None), eyes


def hit_in(world: Gallery, times: int) -> Ended:
    """Hit some things of a gallery, from the first one that it shows."""
    senses, eyes = senses_of(world)
    while not world.targets or world.kind.fades_in or world.kind.grows_in:
        world.clock.now += 0.4
        world._go_on(world.clock.now)
        if world.targets:
            break
    look = senses.look()
    x, y = world.place_of(world.targets[0], look.at)
    likeness = likeness_at(look.colors, eyes.pixel_of((FRAME[0] + x + 6, FRAME[1] + y - 5)))

    return Hitter(senses, likeness, times).run(look)
