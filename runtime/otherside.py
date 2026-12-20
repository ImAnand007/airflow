from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from .longtask import Budget
from .look import PictureRequest
from .progress.screen import Screen


class Pumper(Protocol):
    def pump(self, seconds: float) -> None: ...


class Held(Protocol):
    current: Screen | None

    def expect_delayed_effect(self) -> bool: ...


@dataclass
class OtherSide:
    """A long task waiting for the other side to move, read again without asking the planner."""

    reader: Pumper
    budget: Budget
    pictures: PictureRequest | None = None
    waiting_screen: Screen | None = field(default=None, repr=False)
    rechecks: int = 0

    def began(self, progress: Held) -> None:
        """Remember the screen a wait started on, and expect the effect to arrive late."""
        self.waiting_screen = progress.current
        progress.expect_delayed_effect()

    def should_recheck(self, progress: Held) -> bool:
        """Whether this round reads the screen again instead of asking the planner."""
        if progress.expect_delayed_effect():
            return True

        return (self.budget.is_waiting_for_other_side() and self.waiting_screen is not None
                and progress.current is not None and not self.waiting_screen.change(progress.current))

    def recheck(self, seconds: float | None) -> bool:
        """Hold a recheck round: the picture it took is not the planner's, and no turn is spent."""
        if seconds is None:
            return False

        self.rechecks += 1
        self.credit_picture()
        self.reader.pump(seconds)

        return True

    def credit_picture(self) -> None:
        """Return a recheck's picture to the allowance the planner's own turns draw on."""
        if self.pictures is not None:
            self.pictures.budget.has_room_for(self.budget.pictures + self.rechecks)
