from __future__ import annotations

from typing import TYPE_CHECKING

import numpy

from ..perception.motion import MAX_CARET_WIDTH_POINTS

if TYPE_CHECKING:
    from numpy import ndarray

LEAST_LEVELS_CHANGED = 32            # in any color: two lights may be as bright as each other
LEAST_PIXELS_CHANGED = 6             # of a look at one pixel a point


class Change:
    def __init__(self, *, has_carets: bool, is_visited: bool) -> None:
        """Tell when what is drawn at one place changes, from looks at it one after the other.

        Args:
            has_carets: Whether a caret may blink there, which is no change.
            is_visited: Whether something that moves is there already: it has to leave before anything can come.
        """
        self.is_settled = False              # two looks in a row were the same: a later one that differs is a change
        self._has_carets, self._is_visited = has_carets, is_visited
        self._before: ndarray | None = None

    @property
    def is_restless(self) -> bool:
        """Whether no two looks in a row have been the same, with nothing there that has to leave first."""
        return not self.is_settled and not self._is_visited

    def came(self, seen: ndarray) -> bool:
        """Whether this look shows a change since the place was still."""
        if self._before is None:
            self._before = seen
            return False
        if not self._differs(seen):
            self.is_settled = not self._is_visited
            return False
        if self.is_settled:
            return True

        self._before, self._is_visited = seen, False

        return False

    def _differs(self, seen: ndarray) -> bool:
        if seen.shape != self._before.shape:
            return True

        changed = numpy.abs(seen - self._before).max(axis=2) >= LEAST_LEVELS_CHANGED
        if changed.sum() < LEAST_PIXELS_CHANGED:
            return False

        return not (self._has_carets and _is_a_caret(changed))


def _is_a_caret(changed: ndarray) -> bool:
    """Whether what changed is one thin upright line, as a caret that blinks draws."""
    columns = numpy.nonzero(changed.any(axis=0))[0]

    return int(columns[-1] - columns[0]) + 1 <= MAX_CARET_WIDTH_POINTS
