from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..steering.schema import Look
from .colors import share_of
from .enums import Outcome
from .limits import (LEAST_SHARE_OF_THE_SURFACE, LONGEST_HITTING_IN_SECONDS, LONGEST_UNTIL_THE_COLOR_IN_SECONDS,
                     MOST_LOOKS_MISSED, PAUSE_BETWEEN_LOOKS_IN_SECONDS, SECONDS_IT_STAYS)
from .schema import Ended, Senses

if TYPE_CHECKING:
    from numpy import ndarray


@dataclass
class Turning:
    """Clicks one surface each time that it takes a color."""

    senses: Senses                   # whose looks show the surface alone
    color: str
    times: int
    _clicked: int = field(default=0, init=False)
    _missed: int = field(default=0, init=False)
    _last_look: float | None = field(default=None, init=False)     # without the color
    _delays: list[float] = field(default_factory=list, init=False)

    def run(self) -> Ended:
        """Look at the surface until it took the color as many times as were asked for."""
        clock, began = self.senses.clock, self.senses.clock()
        last_click, is_over = began, False
        since = self._first_of_it()
        while True:
            outcome = self.senses.halted() or self._over(clock() - began, clock() - last_click)
            if outcome is not None:
                return Ended(outcome, self._clicked, self._clicked, 0, tuple(self._delays))

            look = self.senses.look()
            self._missed = 0 if look is not None else self._missed + 1
            has_it = look is not None and self._has_it(look)
            if look is not None and not has_it:
                since, is_over, self._last_look = None, False, look.at
            elif has_it and not is_over and (since is None or clock() - since >= SECONDS_IT_STAYS):
                last_click, is_over = clock(), self._click(look, is_new=since is None)
                continue
            self.senses.rest(PAUSE_BETWEEN_LOOKS_IN_SECONDS)

    def _first_of_it(self) -> float | None:
        """When it was first seen with the color, if it has it from the beginning; it may be about to leave it."""
        look = self.senses.look()

        return look.at if look is not None and self._has_it(look) else None

    def _has_it(self, look: Look) -> bool:
        """Whether most of what is looked at has the color, or most of its middle, as a button is lower than all of it."""
        shown = look.colors, _middle_of(look.colors)

        return any(share_of(self.color, colors) >= LEAST_SHARE_OF_THE_SURFACE for colors in shown)

    def _click(self, look: Look, is_new: bool) -> bool:
        rows, columns = look.colors.shape[:2]
        sent_at = self.senses.clock()
        if not self.senses.click((columns / 2, rows / 2)):
            return False

        self._clicked += 1
        if is_new and self._last_look is not None:
            self._delays.append(sent_at - (self._last_look + look.at) / 2)

        return True

    def _over(self, seconds: float, since_the_last: float) -> Outcome | None:
        if self._clicked >= self.times:
            return Outcome.DONE
        if self._missed >= MOST_LOOKS_MISSED:
            return Outcome.UNSEEN
        if since_the_last > LONGEST_UNTIL_THE_COLOR_IN_SECONDS:
            return Outcome.QUIET if self._clicked else Outcome.NOTHING

        return Outcome.LATE if seconds > LONGEST_HITTING_IN_SECONDS else None


def _middle_of(colors: ndarray) -> ndarray:
    """What is around the middle of a look, half as wide and half as high."""
    rows, columns = colors.shape[0] // 4, colors.shape[1] // 4

    return colors[rows:colors.shape[0] - rows, columns:colors.shape[1] - columns]
