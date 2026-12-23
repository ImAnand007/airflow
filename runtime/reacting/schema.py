from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from statistics import median
from typing import TYPE_CHECKING

from .enums import Outcome

if TYPE_CHECKING:
    from ..steering.schema import Look, Point


@dataclass(frozen=True)
class Senses:
    look: Callable[[], Look | None]
    click: Callable[[Point], bool]           # at a pixel of a look
    may_click: Callable[[Point], bool]       # whether nothing with a risk is there
    clock: Callable[[], float]
    rest: Callable[[float], None]
    halted: Callable[[], Outcome | None]     # why it has to end now, when it has to


@dataclass(frozen=True)
class Ended:
    outcome: Outcome
    clicked: int = 0
    gone: int = 0                            # of the ones that were clicked, those that went away with it
    beside: int = 0                          # clicks that fell next to one that moves
    delays_in_seconds: tuple[float, ...] = ()        # to a click, from between the last look without it and the next

    @property
    def usual_delay_in_seconds(self) -> float | None:
        """The delay in the middle, None when no thing was seen to come."""
        return median(self.delays_in_seconds) if self.delays_in_seconds else None
