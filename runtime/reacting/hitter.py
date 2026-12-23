from __future__ import annotations

from dataclasses import dataclass, field

from ..steering.schema import Look
from .enums import Outcome
from .likeness import Likeness
from .limits import (LONGEST_HITTING_IN_SECONDS, LONGEST_TO_ANSWER_IN_SECONDS, LONGEST_UNTIL_THE_FIRST_IN_SECONDS,
                     LONGEST_WITH_NOTHING_NEW_IN_SECONDS, MOST_AHEAD_IN_SIZES, MOST_FOLLOWERS, MOST_LOOKS_MISSED,
                     MOST_THAT_STAY, PAUSE_BETWEEN_LOOKS_IN_SECONDS, SENDING_LAG_IN_SECONDS, TIMES_THE_SLOWEST)
from .schema import Ended, Senses
from .seen import InSight, Seen, Shot


@dataclass
class Hitter:
    """Clicks each thing that looks like an example as soon as it shows."""

    senses: Senses
    likeness: Likeness
    times: int
    _sight: InSight = field(default_factory=InSight, init=False)
    _clicked: int = field(default=0, init=False)
    _gone: int = field(default=0, init=False)
    _stay: int = field(default=0, init=False)
    _beside: int = field(default=0, init=False)
    _patience: float = field(default=LONGEST_TO_ANSWER_IN_SECONDS, init=False)     # with what was clicked and stays
    _missed: int = field(default=0, init=False)
    _delays: list[float] = field(default_factory=list, init=False)

    def run(self, look: Look | None) -> Ended:
        """Go on from a first look until as many were hit as were asked for, or nothing new comes."""
        clock, began = self.senses.clock, self.senses.clock()
        last_new = began
        while True:
            outcome = self.senses.halted() or self._over(clock() - began, clock() - last_new)
            if outcome is not None:
                return self._ended(outcome)

            if look is not None and self._take(look):
                last_new = clock()
            else:
                self.senses.rest(PAUSE_BETWEEN_LOOKS_IN_SECONDS)
            look = self.senses.look()
            self._missed = 0 if look is not None else self._missed + 1

    def _take(self, look: Look) -> bool:
        """Take in a look and click one thing that is new in it; whether one was clicked."""
        for thing in self._sight.take(self.likeness.things_in(look.colors), look.at):
            if thing.is_awaited:
                self._gone += 1 + thing.followers        # what goes with a click went with the ones before it too
                self._patience = max(self._patience, TIMES_THE_SLOWEST * (look.at - thing.click.at))
        for thing in self._sight.things:
            self._settle(thing, look.at)

        new = [thing for thing in self._sight.things if thing.click is None and self._is_known_enough(thing)]
        if self._clicked >= self.times or not new:
            return False

        return self._click(min(new, key=lambda thing: thing.since))

    def _settle(self, thing: Seen, at: float) -> None:
        """Tell what came of a click on something that is still there: it fell beside it, or did nothing.

        Where others went away at once, one that is still there is the next one, which came to the same place. Where
        they move, one is clicked once more in any case, as the next one may have come by its way.
        """
        if not thing.is_awaited or at - thing.click.at < self._patience:
            return
        if not thing.has_at(thing.click):
            thing.click = None
            self._beside += 1
            self._clicked -= 1
            return
        others_go = self._gone > self._stay
        if thing.followers < (MOST_FOLLOWERS if others_go else int(bool(self._sight.fastest))):
            thing.click, thing.came, thing.followers = None, None, thing.followers + 1
            return

        thing.is_settled = True
        self._stay += 1

    def _is_known_enough(self, thing: Seen) -> bool:
        """Whether it is known where it will be when a click lands: what may go far until then is seen twice."""
        if len(thing.shots) > 1:
            return True

        fastest, ahead = self._sight.fastest, self.senses.clock() + SENDING_LAG_IN_SECONDS - thing.since

        return fastest is not None and fastest * ahead <= MOST_AHEAD_IN_SIZES * thing.size

    def _click(self, thing: Seen) -> bool:
        now = self.senses.clock()
        place = thing.place_at(now + SENDING_LAG_IN_SECONDS)
        if not self.senses.may_click(place):
            thing.click, thing.is_settled = Shot(now, place), True
            return False
        if not self.senses.click(place):
            return False

        thing.click = Shot(now + SENDING_LAG_IN_SECONDS, place)
        self._clicked += 1
        if thing.came is not None:
            self._delays.append(now - thing.came)

        return True

    def _over(self, seconds: float, with_nothing_new: float) -> Outcome | None:
        if self._missed >= MOST_LOOKS_MISSED:
            return Outcome.UNSEEN
        if self._stay >= MOST_THAT_STAY and not self._gone:
            return Outcome.DEAF
        if self._clicked >= self.times and not any(thing.is_awaited for thing in self._sight.things):
            return Outcome.DONE
        if not self._clicked and seconds > LONGEST_UNTIL_THE_FIRST_IN_SECONDS:
            return Outcome.NOTHING
        if self._clicked and with_nothing_new > LONGEST_WITH_NOTHING_NEW_IN_SECONDS:
            return Outcome.QUIET

        return Outcome.LATE if seconds > LONGEST_HITTING_IN_SECONDS else None

    def _ended(self, outcome: Outcome) -> Ended:
        return Ended(outcome, self._clicked, self._gone, self._beside, tuple(self._delays))
