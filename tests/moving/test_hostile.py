from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field, replace

import numpy
import pytest

from runtime.aiming.enums import Outcome as Aimed
from runtime.placing.enums import Outcome as Placed
from runtime.placing.placer import Placer, Senses
from runtime.placing.schema import Place
from runtime.steering.enums import Outcome as Steered
from runtime.steering.eyes import Eyes
from runtime.steering.schema import Look, Point
from tests.aiming import worlds as aiming
from tests.placing import worlds as placing
from tests.steering import worlds as steering

SLOW_LOOKS = (0.1, 0.2)
LIES = ("nothing", "black", "noise", "frozen", "shifted", "late")
ODD_POINTS: tuple[Point, ...] = ((0.0, 0.0), (-80.0, -80.0), (9999.0, 9999.0), (250.0, 200.0))


@dataclass
class Liar:
    """Looks at a world, some of which show it as no window does."""

    look: Callable[[], Look | None]
    late: Callable[[float], None]
    chance: random.Random
    share: float
    kept: Look | None = field(default=None, init=False)

    def __call__(self) -> Look | None:
        shown = self.look()
        self.kept = self.kept or shown
        if self.chance.random() > self.share:
            return shown

        lie = self.chance.choice(LIES)
        if lie == "nothing":
            return None
        if lie == "late":
            self.late(self.chance.uniform(0.2, 3.0))

        return replace(shown, colors=self._colors(lie, shown.colors))

    def _colors(self, lie: str, colors: numpy.ndarray) -> numpy.ndarray:
        if lie == "black":
            return numpy.zeros_like(colors)
        if lie == "noise":
            return numpy.random.default_rng(self.chance.randrange(999)).integers(0, 256, colors.shape).astype(numpy.int16)
        if lie == "shifted":
            return numpy.roll(colors, self.chance.randrange(-40, 40), axis=self.chance.choice((0, 1)))

        return self.kept.colors if lie == "frozen" else colors


@dataclass
class Stop:
    """A stop that is asked for once it was looked at some times, and what is pressed after it."""

    after: int
    press: Callable[[str], bool]
    asked: int = field(default=0, init=False)
    pressed_after: list[str] = field(default_factory=list, init=False)

    def halted(self) -> Steered | None:
        self.asked += 1

        return Steered.STOPPED if self.asked > self.after else None

    def pressing(self, combo: str) -> bool:
        if self.asked > self.after:
            self.pressed_after.append(combo)

        return self.press(combo)


@pytest.mark.parametrize("seed", [0, 2, 3, 4])
def test_steering_ends_with_an_outcome_whatever_the_looks_show(seed: int) -> None:
    chance = random.Random(seed)
    pilot, _ = steering.piloted(world := steering.Crawler(steering.Kind(looks=SLOW_LOOKS), seed))
    pilot.senses = replace(pilot.senses, look=Liar(pilot.senses.look, world.clock.pump, chance, 0.3))

    ended = pilot.take_to(chance.choice(ODD_POINTS))
    pilot.keep(1.0)

    assert isinstance(ended.outcome, Steered)


@pytest.mark.parametrize("seed", range(6))
def test_placing_ends_with_an_outcome_whatever_the_looks_show(seed: int) -> None:
    chance, world = random.Random(seed), placing.Stack(placing.Kind(looks=SLOW_LOOKS), seed)
    placer = placer_for(world)
    placer.senses = replace(placer.senses, look=Liar(placer.senses.look, world.clock.pump, chance, 0.2))

    ended = [placer.place(Place(x, chance.randrange(4))) for x, _ in ODD_POINTS]

    assert all(isinstance(each.outcome, Placed) for each in ended)


@pytest.mark.parametrize("seed", range(4))
def test_aiming_ends_with_an_outcome_whatever_the_looks_show(seed: int) -> None:
    chance, world = random.Random(seed), aiming.Hanging(aiming.Kind(looks=SLOW_LOOKS), seed)
    aimer, eyes = aiming.aimer_for(world)
    aimer.senses = replace(aimer.senses, look=Liar(aimer.senses.look, world.clock.pump, chance, 0.1))

    aimed = aimer.aim(chance.choice((eyes.pixel_of(aiming.MIDDLE), *ODD_POINTS)), chance.choice(ODD_POINTS))

    assert isinstance(aimed.outcome, Aimed)


@pytest.mark.parametrize("after", [0, 1, 7, 30, 90, 200])
def test_no_key_is_sent_after_a_stop(after: int) -> None:
    pilot, eyes = steering.piloted(crawler := steering.Crawler(steering.Kind(), 5))
    steering_stop = Stop(after, crawler.press)
    pilot.senses = replace(pilot.senses, halted=steering_stop.halted, press=steering_stop.pressing)
    placer = placer_for(stack := placing.Stack(placing.Kind(), 5))
    placing_stop = Stop(after, stack.press)
    placer.senses = replace(placer.senses, halted=placing_stop.halted, press=placing_stop.pressing)
    aimer, window = aiming.aimer_for(launcher := aiming.Launcher(aiming.Kind(), 5))
    aiming_stop = Stop(after, launcher.press)
    aimer.senses = replace(aimer.senses, halted=aiming_stop.halted, press=aiming_stop.pressing)

    pilot.take_to((250.0, 200.0))
    placer.place(Place(330.0, 1))
    aimer.aim(window.pixel_of(aiming.MIDDLE), (100.0, 60.0))

    assert not steering_stop.pressed_after and not placing_stop.pressed_after and not aiming_stop.pressed_after


def placer_for(world: placing.Stack) -> Placer:
    eyes = Eyes(steering.Screen(world), 42, placing.FRAME, world.clock)

    return Placer(Senses(eyes.look, world.press, world.clock, world.clock.pump, lambda: None, eyes.box_of(placing.FRAME)))
