"""Double Escape and the shared lifetime of listen-only safety taps."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from types import ModuleType
from typing import Protocol

from . import keys
from .host import taps
from .safety import StopFlag

ESCAPE = 53

_DISABLED_TAP_NAMES = ("kCGEventTapDisabledByTimeout", "kCGEventTapDisabledByUserInput")


def disabled_tap_types(quartz: object) -> frozenset[int]:
    """The event types macOS sends to a tap's callback when it turns the tap off."""
    values = (getattr(quartz, name, None) for name in _DISABLED_TAP_NAMES)
    return frozenset(value for value in values if isinstance(value, int))


class GuardStop(StopFlag):
    def __init__(self) -> None:
        super().__init__()
        self._lost = threading.Event()

    def lose_guard(self) -> None:
        """Keep a failed guard stopped across command resets."""
        self._lost.set()
        self.set()

    def is_set(self) -> bool:
        """Include permanent guard loss in every stop check."""
        return super().is_set() or self._lost.is_set()


class TapHealth:
    def __init__(self, enable: Callable[[], bool]) -> None:
        self._enable = enable
        self.is_lost = False

    def recover(self) -> bool:
        """Ask the platform to listen again, and say whether the tap came back."""
        if self.is_lost:
            return False

        try:
            recovered = bool(self._enable())
        except Exception:  # noqa: BLE001  a tap that cannot be enabled again is a lost guard
            recovered = False

        self.is_lost = not recovered
        return recovered


class EventWatcher(Protocol):
    @property
    def is_healthy(self) -> bool: ...


@dataclass
class GuardSet:
    stop: StopFlag
    escape: EventWatcher
    takeover: EventWatcher | None
    warnings: list[str] = field(default_factory=list)

    @property
    def is_healthy(self) -> bool:
        """Whether both guards can still stop the agent: a missing takeover is not healthy."""
        if not self.escape.is_healthy:
            return False

        return self.takeover is not None and self.takeover.is_healthy


class TapWatcher:
    def __init__(self, stop: StopFlag) -> None:
        self.stop = stop
        self.ok = False
        self.health: TapHealth | None = None
        self._ready = threading.Event()

    @property
    def is_healthy(self) -> bool:
        """Whether the tap was verified and its loop is still running."""
        return self.ok and self.health is not None and not self.health.is_lost

    def start(self, timeout: float = 2.0) -> bool:
        """Wait for a verified tap on its own thread."""
        threading.Thread(target=self._run, name=type(self).__name__, daemon=True).start()
        return self._ready.wait(timeout) and self.is_healthy

    def tap_disabled(self) -> None:
        """macOS turned the tap off: enable it again, or stop everything when it will not listen."""
        if self.health is not None and self.health.recover():
            return

        self.tap_lost()

    def tap_lost(self) -> None:
        """Stop execution before any input cleanup."""
        self.ok = False
        if isinstance(self.stop, GuardStop):
            self.stop.lose_guard()
        else:
            self.stop.set()

    def _run(self, platform: ModuleType | None = None) -> None:
        try:
            quartz = platform if platform is not None else taps.platform()
            taps.listen(quartz, self._create_tap(quartz), self._activate)
        finally:
            self.tap_lost()
            self._ready.set()

    def _activate(self, enable: Callable[[], bool]) -> bool:
        self.health = TapHealth(enable)
        self.ok = self.health.recover()
        if not self.ok:
            return False

        self._ready.set()
        return self.ok

    def _create_tap(self, quartz: ModuleType) -> object:
        raise NotImplementedError


class EscapeWatcher(TapWatcher):
    def __init__(self, stop: StopFlag, window_s: float = 0.45, on_stop: Callable[[], None] | None = None) -> None:
        super().__init__(stop)
        self.window, self.on_stop = window_s, on_stop
        self._release: Callable[[], int] = keys.release_owned
        self.last: float | None = None

    def _create_tap(self, Q: ModuleType) -> object:
        disabled = disabled_tap_types(Q)

        def cb(proxy, kind, event, refcon):
            if kind in disabled:                 # the system took the tap away: never go deaf silently
                self.tap_disabled()
                return event
            if keys.is_ours(event):               # the agent's own Escape key is not the stop gesture
                return event
            if kind == Q.kCGEventKeyDown and Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventKeycode) == ESCAPE \
                    and not Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventAutorepeat):
                self._maybe_stop()
            return event

        return Q.CGEventTapCreate(Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap, Q.kCGEventTapOptionListenOnly,
                                  Q.CGEventMaskBit(Q.kCGEventKeyDown), cb, None)

    def _maybe_stop(self) -> None:
        """A second Escape within the window stops the command and drops whatever the agent holds."""
        now = time.monotonic()
        previous = self.last
        self.last = now
        if previous is None or now - previous > self.window:
            return

        self.stop.set()
        self._release()
        if self.on_stop:
            self.on_stop()
