"""User takeover: the moment the person touches the keyboard or the mouse, the agent stops.

The executor arms a watcher (`acting`) around each action it takes. A listen-only event tap
on a daemon thread feeds events to `classify`, which keeps the whole decision in one pure
place: our own events (tagged by runtime.keys) are ignored, a key press, a mouse button or a
scroll is always the user, and pointer movement counts only past a threshold, so a hand
resting on the trackpad does not stop the agent. On the first user input the watcher sets the
stop flag, releases only inputs the agent holds and reports the kind, once per arming.

Movement is summed over a short window instead of measured event by event: a slow drag moves
a few points per event, never past a per-event threshold, yet it is plainly the user.

`paused` (and `confirming`) is the trusted confirmation-dialog state: the user's click on our
dialog is a real click and must not read as a takeover. It ignores input without taking the tap
out, so Escape (runtime/stop.py, its own tap) still stops, and resets the movement baseline
when the dialog closes. Stopping releases only inputs the agent owns (`keys.release_owned`).

The tap is installed the way runtime/stop.py: EscapeWatcher installs its own, and like it,
`start` returns False when the tap cannot be created (no permission) instead of pretending
the watcher works. A tap macOS disables is enabled again (`TapHealth`); when it will not come
back the watcher lets go of the inputs it owns and stops the agent at once.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from contextlib import contextmanager
from types import ModuleType

from . import handover, keys
from . import target as command_target
from .host import events
from .stop import TapWatcher, disabled_tap_types

MOVE_THRESHOLD_PX = 40.0
# How far back the user's movement is summed. Long enough for a slow drag to show, short
# enough that a hand that keeps jittering in place does not add up to a takeover.
MOVE_WINDOW_S = 0.3

# CG event types we listen for, mapped to the small vocabulary classify understands:
# "key" (a key went down), "mouse" (a mouse button), "scroll", "move" (the pointer moved).
_EVENT_NAMES = (
    ("kCGEventKeyDown", "key"),
    ("kCGEventLeftMouseDown", "mouse"),
    ("kCGEventRightMouseDown", "mouse"),
    ("kCGEventOtherMouseDown", "mouse"),
    ("kCGEventScrollWheel", "scroll"),
    ("kCGEventMouseMoved", "move"),
    ("kCGEventLeftMouseDragged", "move"),
    ("kCGEventRightMouseDragged", "move"),
    ("kCGEventOtherMouseDragged", "move"),
)

_USER_KINDS = frozenset({"key", "mouse", "scroll"})
_SWITCHING_KINDS = frozenset({"key", "mouse"})     # the input that changes the app in front


def classify(kind: str, ours: bool, moved_px: float, threshold_px: float = MOVE_THRESHOLD_PX) -> str:
    """Decide what one event means: "ours", "user" or "ignore".

    `ours` wins: the agent must never stop itself. Movement is the only kind that can be
    ignored, because a resting hand jitters the pointer without the user meaning to act.
    """
    if ours:
        return "ours"
    if kind == "move":
        return "user" if moved_px > threshold_px else "ignore"
    if kind in _USER_KINDS:
        return "user"
    return "ignore"


class TakeoverWatcher(TapWatcher):
    """Stops the agent on user input. It only reacts while armed: around one action, or for a
    whole command from its first action until it ends."""

    def __init__(self, stop, on_takeover=None, clock: Callable[[], float] = time.monotonic):
        super().__init__(stop)
        self.on_takeover = on_takeover
        self._clock = clock
        self._release: Callable[[], int] = keys.release_owned
        self._armed = False
        self.ignore_keycodes: set[int] = set()   # the key the user holds to talk is not the user taking over
        self._depth = 0                    # how many holders keep it armed: an action inside a whole command
        self._paused = 0
        self._lock = threading.RLock()
        self._reacted = False
        self._last: tuple[float, float] | None = None
        self._moves: deque[tuple[float, float]] = deque()

    def tap_lost(self) -> None:
        """The takeover tap can no longer be heard: let go of our inputs and stop the agent."""
        was_active = self.ok
        super().tap_lost()
        if was_active:
            self._release()

    def arm(self) -> None:
        """Start reacting to the user's hand. Counted: a command arms it from its first action
        to its end, and each action arms it again inside; it stays armed until all let go."""
        with self._lock:
            if self._depth == 0:
                self._reacted, self._last = False, None
                self._moves.clear()
            self._depth += 1
            self._armed = True

    def disarm(self) -> None:
        with self._lock:
            self._depth = max(0, self._depth - 1)
            self._armed = self._depth > 0

    @contextmanager
    def acting(self):
        """Arm the watcher for the block, and let go on the way out."""
        self.arm()
        try:
            yield self
        finally:
            self.disarm()

    @contextmanager
    def paused(self):
        """Ignore physical input for the trusted confirmation dialog, keeping the tap installed.

        The user's click on Yes is an answer, not taking the Mac back; another input after the
        dialog closes still counts. Movement baseline is reset when the trust window closes so
        the pointer's trip to the dialog is never mistaken for a drag. Escape has its own
        listener and stays live throughout.
        """
        with self._lock:
            if self._paused == 0:
                self._last = None
                self._moves.clear()
            self._paused += 1
        try:
            yield self
        finally:
            with self._lock:
                self._paused = max(0, self._paused - 1)
                if self._paused == 0:
                    self._last = None
                    self._moves.clear()

    @contextmanager
    def confirming(self):
        """The confirmation dialog is its own trusted state, separate from acting."""
        with self.paused():
            yield self

    def _create_tap(self, Q: ModuleType) -> object:
        disabled = disabled_tap_types(Q)

        by_type = {}
        mask = 0
        for name, kind in _EVENT_NAMES:
            const = getattr(Q, name)
            by_type[const] = kind
            mask |= Q.CGEventMaskBit(const)

        def cb(proxy, type_, event, refcon):
            if type_ in disabled:                # the system took the tap away: never go deaf silently
                self.tap_disabled()
                return event
            kind = by_type.get(type_)
            if kind is not None:
                self._on_event(kind, event)
            return event

        return Q.CGEventTapCreate(Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap, Q.kCGEventTapOptionListenOnly,
                                  mask, cb, None)

    def _on_event(self, kind: str, event) -> None:
        """Handle one event. The tap callback does only this, and tests call it directly."""
        with self._lock:
            if self._paused or self._is_the_key_to_talk(kind, event):
                return
            if kind in _SWITCHING_KINDS and not keys.is_ours(event):
                handover.forget()        # the app that comes forward now is theirs, not one the last action opened
            if not self._armed or self._reacted:
                return
            ours = keys.is_ours(event)
            if not ours and command_target.is_in_background():
                return                   # the user is working in another app: the command is not theirs to stop
            moved = self._moved(event) if kind == "move" and not ours else 0.0
            if classify(kind, ours, moved) != "user":
                return
            self._reacted = True
        self.stop.set()
        self._release()
        if self.on_takeover:
            self.on_takeover(kind)

    def _is_the_key_to_talk(self, kind: str, event) -> bool:
        return kind == "key" and bool(self.ignore_keycodes) and self._keycode(event) in self.ignore_keycodes

    @staticmethod
    def _keycode(event) -> int | None:
        try:
            keys.warm()
            return events.event_keycode(event)
        except Exception:  # noqa: BLE001  an event we cannot read is treated as any other key
            return None

    def _moved(self, event) -> float:
        """How far the pointer moved in the last window, in points.

        The first move after arming is only the baseline and adds nothing. Every move after it
        is added to a window that slides with the clock, so a slow drag (a few points per
        event, under any per-event threshold) still reaches the sum, while a hand that keeps
        jittering in place never does.
        """
        keys.warm()
        cur = events.event_location(event)
        last = self._last
        self._last = cur
        if last is None:
            return 0.0
        now = self._clock()
        self._moves.append((now, ((cur[0] - last[0]) ** 2 + (cur[1] - last[1]) ** 2) ** 0.5))
        while self._moves and self._moves[0][0] < now - MOVE_WINDOW_S:
            self._moves.popleft()
        return sum(moved for _, moved in self._moves)
