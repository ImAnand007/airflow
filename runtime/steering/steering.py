from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from .enums import Outcome
from .eyes import Eyes
from .keeper import Keeper
from .limits import WINDOW_ASKED_EVERY_IN_SECONDS
from .pilot import Pilot, Senses
from .schema import Ended, Point

if TYPE_CHECKING:
    from ..moving.identity import SameWindow
    from ..perception.schema import Region

GOES_ON = frozenset({Outcome.REACHED, Outcome.GONE})     # the next point is still worth going to
ENDS_ALL = frozenset({Outcome.STOPPED, Outcome.LOST, Outcome.UNSEEN})


class Hands(Protocol):
    def focus_acting(self) -> AbstractContextManager[object]: ...

    def _press(self, combo: str) -> bool: ...


@dataclass(frozen=True)
class Surface:
    eyes: Eyes
    window: SameWindow
    frame: Region                    # of the element it moves in, on the screen


@dataclass
class Steering:
    """Steers what moves by itself in the window of a request, and keeps it safe between two lines."""

    stopped: Callable[[], bool]
    rest: Callable[[float], None]
    _pilot: Pilot | None = field(default=None, init=False)
    _seen_with: Eyes | None = field(default=None, init=False)
    _keeper: Keeper | None = field(default=None, init=False)

    @property
    def has_mover(self) -> bool:
        """Whether something that moves by itself was found, and still moves."""
        return self._pilot is not None and bool(self._pilot.tracks)

    @property
    def is_steered(self) -> bool:
        """Whether something in the window was seen to turn with the arrow keys, and still moves."""
        return self.has_mover and self._pilot.has_answered

    def take(self, hands: Hands, surface: Surface, places: Sequence[Point]) -> list[Ended]:
        """Steer to some places of the screen, one after the other; how each leg ended, the fronts on the screen."""
        self.let_go()
        pilot, eyes = self._pilot_for(hands, surface), surface.eyes
        ended: list[Ended] = []
        for place in places:
            ended.append(pilot.take_to(eyes.pixel_of(place)))
            if ended[-1].outcome not in GOES_ON:
                break
        if pilot.tracks and ended[-1].outcome not in ENDS_ALL | {Outcome.DEAF}:
            self._keeper = Keeper(hands.focus_acting)
            self._keeper.start(pilot)

        return [each.at(eyes.place_of(each.front)) if each.front is not None else each for each in ended]

    def let_go(self) -> None:
        """Stop keeping it safe: the next line has come, or the request is over."""
        keeper, self._keeper = self._keeper, None
        if keeper is not None:
            keeper.stop()

    def _pilot_for(self, hands: Hands, surface: Surface) -> Pilot:
        eyes = surface.eyes
        senses = Senses(eyes.look, hands._press, eyes.clock, self.rest, self._halts(surface.window, eyes.clock),
                        eyes.box_of(surface.frame))
        if self._pilot is None or self._seen_with != eyes:
            self._pilot, self._seen_with = Pilot(senses), eyes
        self._pilot.senses = senses

        return self._pilot

    def _halts(self, window: SameWindow, clock: Callable[[], float]) -> Callable[[], Outcome | None]:
        """Whether it has to end now: the stop is asked every time, the window a few times a second."""
        asked_at = float("-inf")

        def halted() -> Outcome | None:
            nonlocal asked_at
            if self.stopped():
                return Outcome.STOPPED
            if clock() - asked_at < WINDOW_ASKED_EVERY_IN_SECONDS:
                return None
            asked_at = clock()

            return None if window.is_still() else Outcome.LOST

        return halted
