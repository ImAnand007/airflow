from __future__ import annotations

import base64
from collections.abc import Callable
from dataclasses import dataclass, field
from io import BytesIO
from typing import Protocol

from .frames.encode import DEFAULT_THUMBNAIL_LONGEST_EDGE, grayscale_thumbnail
from .frames.gate import ChangeGate
from .frames.policy import policy_for
from .longtask import Budget, is_wait
from .look import Picture, PictureRequest
from .progress.messages import DRAWING_CHANGED
from .progress.screen import Screen
from .snapshot import Snapshot

SLICE_SECONDS = 0.25


class Pumper(Protocol):
    def pump(self, seconds: float) -> None: ...


class Held(Protocol):
    current: Screen | None
    history: list[str]

    def expect_delayed_effect(self) -> bool: ...


@dataclass
class OtherSide:
    reader: Pumper
    stopped: Callable[[], bool]
    budget: Budget
    pictures: PictureRequest | None = None
    read_window: Callable[[], Snapshot] | None = None
    waiting_screen: Screen | None = field(default=None, repr=False)
    quick_screen: Screen | None = field(default=None, repr=False)
    rechecks: int = 0
    picture_gate: ChangeGate | None = field(default=None, repr=False)

    def began(self, progress: Held, picture: Picture | None, settled: Snapshot | None = None) -> None:
        """Remember the screen a wait started on, and expect the effect to arrive late."""
        self.waiting_screen = progress.current
        self.quick_screen = self.window_screen() if settled is None else None
        self.picture_gate = ChangeGate(policy_for()) if picture is not None else None
        self.picture_changed(picture)
        progress.expect_delayed_effect()

    def should_recheck(self, progress: Held, picture: Picture | None) -> bool:
        """Whether this round reads the screen again instead of asking the planner."""
        screen_change = (self.waiting_screen.change(progress.current)
                         if self.waiting_screen is not None and progress.current is not None else "")
        picture_change = self.picture_changed(picture)
        if self.budget.is_waiting_for_other_side() and (screen_change or picture_change):
            self.record_change(progress.history, screen_change or DRAWING_CHANGED)
            self.waiting_screen = None
            return False

        if progress.expect_delayed_effect():
            return True

        return (self.budget.is_waiting_for_other_side() and self.waiting_screen is not None
                and progress.current is not None and not self.waiting_screen.change(progress.current))

    def picture_changed(self, picture: Picture | None) -> bool:
        """Compare the already captured picture with the wait's first picture."""
        if self.picture_gate is None or picture is None:
            return False

        from PIL import Image

        try:
            encoded = base64.b64decode(picture.data_url.partition(",")[2], validate=True)
            with Image.open(BytesIO(encoded)) as image:
                thumbnail = grayscale_thumbnail(image, DEFAULT_THUMBNAIL_LONGEST_EDGE, 0.0)
                return self.picture_gate.decide(thumbnail).changed_box is not None
        except (OSError, ValueError):
            return False

    def record_change(self, history: list[str], change: str) -> None:
        """Replace the pending wait's stale observation with the observed change."""
        for index in range(len(history) - 1, -1, -1):
            if is_wait(history[index]):
                history[index] = change
                return

    def recheck(self, seconds: float | None, elapsed: float) -> bool:
        """Hold a recheck round: its picture is not the planner's, and its wait is sliced."""
        if seconds is None:
            return False

        self.rechecks += 1
        self.credit_picture()
        self.pause(seconds, elapsed)

        return True

    def pause(self, seconds: float, elapsed: float) -> None:
        """Give the host its wait in short slices, so a stop or the time ceiling is seen promptly."""
        remaining = min(seconds, max(0.0, self.budget.longest_s - elapsed))
        while remaining > 0 and not self.stopped():
            step = min(SLICE_SECONDS, remaining)
            self.reader.pump(step)
            remaining -= step

    def hold(self, seconds: float, elapsed: float, history: list[str], settled: Snapshot | None = None) -> bool:
        """Give the other side its wait in slices, ending it as soon as the screen changes.

        A short wait goes back to the planner next, so the change it saw is told here. With `settled`,
        the quick read that already showed the effect, one slice is enough to see whether it holds still.

        Returns:
            Whether the last look of the wait was compared with its first and showed the same screen.
        """
        remaining = min(seconds, max(0.0, self.budget.longest_s - elapsed))
        if settled is not None:
            remaining, self.quick_screen = min(remaining, SLICE_SECONDS), Screen.read(settled, None)
            self.budget.observed_change()
        waiting, is_still = self.budget.is_waiting_for_other_side(), False
        while remaining > 0 and not self.stopped():
            step = min(SLICE_SECONDS, remaining)
            if waiting:
                allowed = self.budget.poll_wait(step)
                if allowed is None:
                    return is_still
                step = allowed
            self.reader.pump(step)
            remaining -= step
            change = self.screen_change()
            is_still = change == ""
            if change:
                self.budget.observed_change()
                if not waiting:
                    self.record_change(history, change)
                break

        return is_still

    def screen_change(self) -> str | None:
        """How the quick read during a wait differs from the one it started on, or None with nothing to compare."""
        after = self.window_screen() if self.quick_screen is not None else None

        return self.quick_screen.change(after) if after is not None else None

    def window_screen(self) -> Screen | None:
        """The quick read both sides of a wait compare on: no menus and no picture, once each."""
        if self.read_window is None:
            return None
        try:
            return Screen.read(self.read_window(), None)
        except (OSError, RuntimeError, TypeError, ValueError):
            return None

    def credit_picture(self) -> None:
        """Return a recheck's picture to the allowance the planner's own turns draw on."""
        if self.pictures is not None:
            self.pictures.budget.has_room_for(self.budget.pictures + self.rechecks)
