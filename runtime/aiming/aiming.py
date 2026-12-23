from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..steering.guard import Guard
from ..steering.pilot import Senses
from . import words
from .aimer import Aimed, Aimer
from .discs import Disc
from .enums import Outcome
from .limits import LEAST_DISCS, LONGEST_WAY_IN_SECONDS, PAUSE_BETWEEN_FIELDS_IN_SECONDS
from .shots import Field, field_in, shots_in
from .trigger import Trigger

if TYPE_CHECKING:
    from ..steering.eyes import Eyes
    from ..steering.schema import Point
    from ..steering.steering import Hands, Surface


@dataclass
class Aiming:
    """Aims in the window of a request, and reads for each turn where what is held there can go."""

    stopped: Callable[[], bool]
    rest: Callable[[float], None]
    _aimer: Aimer | None = field(default=None, init=False)
    _ahead: Field | None = field(default=None, init=False)        # what was told of the turn before
    _was_aimed: bool = field(default=False, init=False)           # since then
    _has_seen_some: bool = field(default=False, init=False)       # round things ahead of it: the last one counts too
    _seen_with: Eyes | None = field(default=None, init=False)
    _trigger: Trigger = field(default_factory=Trigger, init=False)

    @property
    def is_known(self) -> bool:
        """Whether something that turns with the keys was found in the window."""
        return self._aimer is not None and self._aimer.dial is not None

    def aim(self, hands: Hands, surface: Surface, places: Sequence[Point]) -> Aimed:
        """Turn what turns around the first of two places of the screen until it points to the second one."""
        eyes = surface.eyes
        senses = Senses(eyes.look, hands._press, eyes.clock, self.rest,
                        Guard(self.stopped, surface.window.is_still, eyes.clock), eyes.box_of(surface.frame))
        if self._aimer is None or self._seen_with != eyes:
            self._aimer, self._seen_with = Aimer(senses), eyes
        self._aimer.senses = senses
        middle, point = (eyes.pixel_of(place) for place in places)

        aimed = self._aimer.aim(middle, point)
        self._was_aimed = aimed.outcome is Outcome.AIMED

        return aimed

    def was_sent(self, combo: str) -> None:
        """Take in a key of the planner, which may let go what was aimed."""
        if self._was_aimed:
            self._trigger.was_sent(combo)

    def _field_at_rest(self, eyes: Eyes, held: Disc) -> Field | None:
        """What is ahead of what is held, once nothing that was let go is on its way any more."""
        until, last = eyes.clock() + LONGEST_WAY_IN_SECONDS, None
        while True:
            look = eyes.look()
            now = field_in(look, held, 1 if self._has_seen_some else LEAST_DISCS) if look is not None else None
            self._has_seen_some = self._has_seen_some or now is not None
            if now is not None and last is not None and now.is_same(last) or eyes.clock() >= until:
                return now
            last = now
            self.rest(PAUSE_BETWEEN_FIELDS_IN_SECONDS)

    def note(self, surface: Surface, origin: Point, line_of: Callable[[Sequence[words.Named]], str]) -> str:
        """What the planner is told of what is held and of where it can go; empty when nothing round is held there.

        Args:
            surface: The part of the window to look at.
            origin: Where the picture begins on the screen.
            line_of: The line that aims from a middle to a point, both in the picture.
        """
        held = self._aimer.middle if self.is_known and self._seen_with == surface.eyes else None
        ahead = self._field_at_rest(surface.eyes, held) if held is not None else None
        if ahead is None:
            return ""

        def named(pixel: Point) -> words.Named:
            x, y = surface.eyes.place_of(pixel)

            return round(x - origin[0]), round(y - origin[1])

        shots, middle = shots_in(ahead), named(held.middle)
        lines = [line_of((middle, named(shot.aim))) for shot in shots]

        is_still_held = self._was_aimed and self._ahead is not None and ahead.is_same(self._ahead)
        self._ahead, self._was_aimed = ahead, False
        self._trigger.came_to(is_still_held=is_still_held)

        return words.of(shots, lines, [named(shot.lands) for shot in shots], (middle, len(ahead.discs)),
                        words.key_told(self._trigger.key, is_still_held=is_still_held))
