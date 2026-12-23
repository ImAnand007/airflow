from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from math import dist
from typing import TYPE_CHECKING

from ..steering.guard import Guard
from ..steering.pilot import Senses
from . import words
from .aimer import Aimed, Aimer
from .enums import Outcome
from .limits import PAUSE_BETWEEN_LOOKS_IN_SECONDS, SECONDS_TO_GO
from .pairs import after, pairs_in
from .reading import Reading
from .shots import Shot, shot_at, shots_in
from .sight import Sight
from .trigger import Trigger

if TYPE_CHECKING:
    from ..steering.eyes import Eyes
    from ..steering.schema import Point
    from ..steering.steering import Hands, Surface


SAME_POINT_IN_PIXELS = 1.5


@dataclass(frozen=True)
class Way:
    shot: Shot
    fewest: int                      # how many things hang there when it is taken


@dataclass
class Aiming:
    """Aims in the window of a request, and reads for each turn where what is held there can go."""

    stopped: Callable[[], bool]
    rest: Callable[[float], None]
    _aimer: Aimer | None = field(default=None, init=False)
    _reading: Reading | None = field(default=None, init=False)
    _told: list[Way] = field(default_factory=list, init=False)    # the ways the last note had
    _fewest: int = field(default=0, init=False)                   # how many things hung there then
    _name: Callable[[Point], words.Named] | None = field(default=None, init=False)     # a pixel as a point of the picture
    _was_aimed: bool = field(default=False, init=False)           # since then
    _seen_with: Eyes | None = field(default=None, init=False)
    _is_still_held: bool = field(default=False, init=False)       # after every key that may let it go
    _is_sent: bool = field(default=False, init=False)             # a key, since it was aimed
    _tried: set[str] = field(default_factory=set, init=False)     # keys that were sent with no line for them
    _trigger: Trigger = field(default_factory=Trigger, init=False)

    @property
    def is_known(self) -> bool:
        """Whether something that turns with the keys was found in the window."""
        return self._aimer is not None and self._aimer.dial is not None

    def aim(self, hands: Hands, surface: Surface, places: Sequence[Point], wake: Callable[[], bool] | None = None) -> Aimed:
        """Turn what turns around the first of two places of the screen until it points to the second one.

        Args:
            hands: What sends the keys.
            surface: The part of the window it is in.
            places: The point it turns around and the one to point to.
            wake: Clicks on it, for a drawing that takes keys only from then on; None when it may not be clicked.
        """
        eyes = surface.eyes
        senses = Senses(eyes.look, hands._press, eyes.clock, self.rest,
                        Guard(self.stopped, surface.window.is_still, eyes.clock), eyes.box_of(surface.frame))
        if self._aimer is None or self._seen_with != eyes:
            self._aimer, self._seen_with, self._reading = Aimer(senses), eyes, Reading(eyes, self.rest)
        self._aimer.senses, self._aimer.wake = senses, wake
        middle, point = (eyes.pixel_of(place) for place in places)

        aimed = self._aimer.aim(middle, point)
        self._was_aimed = aimed.outcome is Outcome.AIMED
        planned = next((way for way in self._told if dist(way.shot.aim, point) <= SAME_POINT_IN_PIXELS), None)

        return self._as_it_is_now(aimed, planned) if self._was_aimed and planned is not None else aimed

    def _as_it_is_now(self, aimed: Aimed, planned: Way) -> Aimed:
        """Look again right before it goes: where what is held by now can no longer go as planned, it is aimed at the best way."""
        held = self._aimer.middle
        ahead = self._reading.at_rest(held, planned.fewest) if held is not None else None
        best = next(iter(shots_in(ahead)), None) if ahead is not None else None
        still = shot_at(ahead, planned.shot.aim) if best is not None else None
        if best is None or still is not None and still.worth >= min(planned.shot.worth, best.worth):
            return aimed

        other = self._aimer.aim(held.middle, best.aim)
        self._was_aimed = other.outcome is Outcome.AIMED

        return replace(other, instead=self._name(best.aim)) if self._name is not None else other

    def was_sent(self, combo: str) -> None:
        """Take in a key of the planner, which may let go what was aimed."""
        self._is_sent = self._was_aimed
        if self._was_aimed:
            self._trigger.was_sent(combo)

    def make_it_go(self, press: Callable[[str], bool]) -> None:
        """See whether what was aimed went right after the key, and send the next one that may let it go until one does.

        It may also go by itself, so only what happens within a moment of a key is taken for the work of that key.
        """
        is_sent, self._is_sent = self._is_sent, False
        sight = self._aimer.sight() if is_sent else None
        if sight is None:
            return

        has_gone = self._goes(self._aimer.senses, sight)
        self._trigger.came_to(is_still_held=not has_gone)
        sent_now: set[str] = set()
        while not has_gone and self._aimer.senses.halted() is None:
            key = self._trigger.key
            if key in sent_now or key in self._tried and not self._trigger.has_worked(key):
                break
            sent_now.add(key)
            self._tried.add(key)
            self._trigger.was_sent(key)
            has_gone = press(key) and self._goes(self._aimer.senses, sight)
            self._trigger.came_to(is_still_held=not has_gone)
        self._is_still_held, self._was_aimed = not has_gone, False

    def _goes(self, senses: Senses, sight: Sight) -> bool:
        """Whether what is held is drawn anew within a moment, or something is on its way from there."""
        until = senses.clock() + SECONDS_TO_GO
        while senses.clock() < until and senses.halted() is None:
            look = senses.look()
            if look is not None and sight.has_gone_in(look):
                return True
            senses.rest(PAUSE_BETWEEN_LOOKS_IN_SECONDS)

        return False

    def note(self, surface: Surface, origin: Point, line_of: Callable[[Sequence[words.Named]], str]) -> str:
        """What the planner is told of what is held and of where it can go; empty when nothing round is held there.

        Args:
            surface: The part of the window to look at.
            origin: Where the picture begins on the screen.
            line_of: The line that aims from a middle to a point, both in the picture.
        """
        held = self._aimer.middle if self.is_known and self._seen_with == surface.eyes else None
        ahead = self._reading.at_rest(held, self._fewest) if held is not None else None
        if ahead is None:
            return ""

        def named(pixel: Point) -> words.Named:
            x, y = surface.eyes.place_of(pixel)

            return round(x - origin[0]), round(y - origin[1])

        pairs, middle = pairs_in(ahead), named(held.middle)
        self._name, self._fewest, self._was_aimed = named, len(ahead.discs), False
        self._told = [Way(first, len(ahead.discs)) for first, _ in pairs]
        self._told += [Way(second, len(after(ahead, first).discs)) for first, second in pairs if second is not None]
        options = [words.Option(tuple(shot for shot in pair if shot is not None),
                                tuple(line_of((middle, named(shot.aim))) for shot in pair if shot is not None),
                                tuple(named(shot.lands) for shot in pair if shot is not None)) for pair in pairs]
        is_still_held, self._is_still_held = self._is_still_held, False

        return words.of(options, (middle, len(ahead.discs)), words.key_told(self._trigger.key, is_still_held=is_still_held))
