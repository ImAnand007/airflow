from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from .enums import Outcome
from .eyes import Eyes
from .guard import Guard
from .keeper import Keeper
from .pilot import Pilot, Senses
from .schema import WAYS, Ended, Point, Way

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
    _hands: Hands | None = field(default=None, init=False)
    _sent_way: Way | None = field(default=None, init=False)     # of the last arrow key the planner sent itself
    fault: Exception | None = field(default=None, init=False)   # what broke while it was kept safe, once something did

    @property
    def has_mover(self) -> bool:
        """Whether something that moves by itself was found, and still moves."""
        return self._pilot is not None and bool(self._pilot.tracks)

    @property
    def is_steered(self) -> bool:
        """Whether something in the window was seen to turn with the arrow keys."""
        return self._pilot is not None and self._pilot.has_answered

    def take(self, hands: Hands, surface: Surface, places: Sequence[Point]) -> list[Ended]:
        """Steer to some places of the screen, one after the other; how each leg ended, the fronts on the screen."""
        self.let_go()
        self._hands = hands
        pilot, eyes = self._pilot_for(hands, surface), surface.eyes
        ended: list[Ended] = []
        for place in places:
            ended.append(pilot.take_to(eyes.pixel_of(place)))
            if ended[-1].outcome not in GOES_ON:
                break
        if (pilot.tracks or pilot.has_answered) and ended[-1].outcome not in ENDS_ALL | {Outcome.DEAF}:
            self._keep(hands, pilot)

        return [each.at(eyes.place_of(each.front)) if each.front is not None else each for each in ended]

    def was_sent(self, combo: str, hands: Hands) -> None:
        """Note a bare key the planner sent itself, and what sent it."""
        self._hands = hands
        self._sent_way = next((way for way, name in WAYS.items() if name == combo), self._sent_way)

    def watch_over(self, surface: Surface) -> None:
        """Keep safe what was steered, or what goes the way of the last arrow key the planner sent, and nothing else."""
        is_kept = self._keeper is not None and self._keeper.is_running
        if is_kept or self._hands is None or not (self.is_steered or self._sent_way):
            return

        self.let_go()
        pilot = self._pilot_for(self._hands, surface)
        pilot.last_way = self._sent_way
        self._keep(self._hands, pilot)

    def let_go(self) -> None:
        """Stop keeping it safe: the next line has come, or the request is over."""
        keeper, self._keeper = self._keeper, None
        if keeper is None:
            return

        if not keeper.stop():
            self._pilot = None           # its thread still has it: what comes next begins with another one
        self.fault = self.fault or keeper.fault

    def _keep(self, hands: Hands, pilot: Pilot) -> None:
        self._keeper = Keeper(hands.focus_acting, self.stopped)
        self._keeper.start(pilot)

    def _pilot_for(self, hands: Hands, surface: Surface) -> Pilot:
        eyes = surface.eyes
        senses = Senses(eyes.look, hands._press, eyes.clock, self.rest, Guard(self.stopped, surface.window.is_still, eyes.clock),
                        eyes.box_of(surface.frame))
        if self._pilot is None or self._seen_with != eyes:
            self._pilot, self._seen_with = Pilot(senses), eyes
        self._pilot.senses = senses

        return self._pilot
