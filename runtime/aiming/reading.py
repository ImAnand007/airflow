from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from math import dist
from typing import TYPE_CHECKING

from .discs import Disc
from .hanging import Field, Known, field_in, known_in
from .limits import (LEAST_DISCS, LONGEST_HIDDEN_IN_SECONDS, LONGEST_WAY_IN_SECONDS, PAUSE_BETWEEN_FIELDS_IN_SECONDS)

if TYPE_CHECKING:
    from ..steering.eyes import Eyes
    from ..steering.schema import Look

GOES_UP_IN_RADII = 0.2               # from one look to the next, for what was let go and has not come to lie


@dataclass
class Reading:
    """Reads what hangs ahead of what is held, with what it learned of its size and of the line it hangs from."""

    eyes: Eyes
    rest: Callable[[float], None]
    _known: Known | None = field(default=None, init=False)

    def at_rest(self, held: Disc, fewest: int) -> Field | None:
        """What hangs once nothing that was let go is on its way up any more.

        Args:
            held: What is held, and where.
            fewest: How many things are expected: with fewer a message may hide some that comes and goes, so it is
                looked at for longer.
        """
        began, last, best = self.eyes.clock(), None, None
        while True:
            look = self.eyes.look()
            now = self._read(look, held) if look is not None else None
            waited = self.eyes.clock() - began
            if now is not None and last is not None and now.is_same(last) and not _goes_up(last, now):
                best = now if best is None or len(now.discs) > len(best.discs) else best
                if len(best.discs) >= fewest or waited >= LONGEST_HIDDEN_IN_SECONDS:
                    return best
            if waited >= LONGEST_WAY_IN_SECONDS:
                return best or now
            last = now
            self.rest(PAUSE_BETWEEN_FIELDS_IN_SECONDS)

    def _read(self, look: Look, held: Disc) -> Field | None:
        """What hangs in one look; its size is learned with the first things, as few of them would tell it badly."""
        if self._known is not None:
            now = field_in(look, held, self._known, least=1)
        else:
            known = known_in(look, held)
            now = field_in(look, held, known, LEAST_DISCS) if known is not None else None
        if now is not None:
            self._known = replace(self._known or known, top=now.top)

        return now


def _goes_up(before: Field, now: Field) -> bool:
    """Whether something that does not hang is higher than it was a look before."""
    for disc in now.loose:
        was = min(before.loose, key=lambda other: dist(other.middle, disc.middle), default=None)
        if was is None or was.middle[1] - disc.middle[1] > GOES_UP_IN_RADII * disc.radius:
            return True

    return False
