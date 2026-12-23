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
from .onwatch import QUICK_READ, Watch
from .progress.messages import DRAWING_CHANGED
from .progress.screen import Screen
from .snapshot import Snapshot

SLICE_SECONDS = 0.25
FIGURES_SECONDS = 2.0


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
    watch: Watch | None = None
    began_at_s: float = field(default=0.0, repr=False)
    has_moved: bool = field(default=False, repr=False)
    last_read: Snapshot | None = field(default=None, repr=False)     # the last quick look of a wait

    def began(self, progress: Held, picture: Picture | None, settled: Snapshot | None = None) -> None:
        """Remember the screen a wait started on, and expect the effect to arrive late."""
        self.waiting_screen = progress.current
        self.quick_screen = self.window_screen() if settled is None else None
        self.picture_gate = ChangeGate(policy_for()) if picture is not None else None
        self.picture_changed(picture)
        self.began_at_s, self.has_moved = self.budget.clock(), False
        progress.expect_delayed_effect()

    def should_recheck(self, progress: Held, picture: Picture | None) -> bool:
        """Whether this round reads the screen again instead of asking the planner."""
        screen_change = (self.news(self.waiting_screen, progress.current)
                         if self.waiting_screen is not None and progress.current is not None else "")
        picture_change = self.picture_news(picture)
        if self.budget.is_waiting_for_other_side() and (screen_change or picture_change):
            self.record_change(progress.history, screen_change or DRAWING_CHANGED)
            self.waiting_screen = None
            return False

        if progress.expect_delayed_effect():
            return True

        return (self.budget.is_waiting_for_other_side() and self.waiting_screen is not None
                and progress.current is not None and not screen_change)

    @property
    def on_watch(self) -> bool:
        """Whether the planner said what this task waits for."""
        return self.watch is not None and self.watch.is_on

    def news(self, before: Screen, after: Screen) -> str:
        """What changed that the planner has to see now. On watch, figures that tick are told only now and then."""
        change = before.change(after)
        if change and self.on_watch and before.says_the_same(after) and not self.are_figures_due():
            return ""

        return change

    def picture_news(self, picture: Picture | None) -> bool:
        """Whether the picture changed. Its pixels do not tell an event from a clock, so on watch they are as figures."""
        has_changed = self.picture_changed(picture)
        if not self.on_watch:
            return has_changed

        self.has_moved = self.has_moved or has_changed

        return self.has_moved and self.are_figures_due()

    def are_figures_due(self) -> bool:
        """Whether figures that change were kept from the planner for as long as they may be."""
        kept_for_s = self.budget.clock() - self.began_at_s

        return kept_for_s >= float(self.budget.limits.get("watch_figures_s", FIGURES_SECONDS))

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

        return self.news(self.quick_screen, after) if after is not None else None

    def window_screen(self) -> Screen | None:
        """The quick read both sides of a wait compare on: no menus and no picture, once each."""
        self.last_read = None
        if self.read_window is None:
            return None
        try:
            snapshot = self.last_read = self.read_window()
        except (OSError, RuntimeError, TypeError, ValueError):
            return None

        if self.watch is not None:
            self.watch.saw(snapshot, QUICK_READ)

        return Screen.read(snapshot, None)

    def credit_picture(self) -> None:
        """Return a recheck's picture to the allowance the planner's own turns draw on."""
        if self.pictures is not None:
            self.pictures.budget.has_room_for(self.budget.pictures + self.rechecks)
