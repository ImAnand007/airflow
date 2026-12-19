from __future__ import annotations

import threading
from collections.abc import Callable
from types import ModuleType
from typing import TYPE_CHECKING

from .holdstate import HoldPress
from .keysettings import _keys, key_names

if TYPE_CHECKING:
    from .host.hold import HoldBridge


class HoldKey:
    """One key, watched system-wide: it is down while the user speaks.

    `handle` is the whole state machine and is pure, so the tap's callback and the tests feed it
    the same three kinds of event. A modifier is read from the flags-changed event of its own
    keycode; an ordinary key from its key-down and key-up. Any other key going down while this
    one is held is a chord (the user is typing a shortcut), which the caller turns into a
    cancelled command. Events the agent posted itself are ignored so it never hears itself.
    If the tap is disabled or its loop ends unexpectedly, the key fails closed for good: the
    current press is cancelled, `held` goes false, later events are rejected and `lost` stays
    true.
    """

    def __init__(self, name: str, on_down=None, on_up=None,
                 bridge: "HoldBridge | ModuleType | None" = None):
        keys = _keys()
        entry = keys.get(name)
        if entry is None:
            name = key_names()[0]
            entry = keys[name]
        self.name = name
        self.keycode = int(entry.get("keycode", 0))
        self.modifier = bool(entry.get("modifier", False))
        self.mask = int(entry.get("mask", 0))
        self.on_down = on_down
        self.on_up = on_up
        self.held = False
        self.chord = False
        self.ok = False
        self._bridge = bridge
        self._press: HoldPress | None = None
        self._ready = threading.Event()
        self._unloop: Callable[[], None] | None = None
        self._lock = threading.RLock()
        self._attempt = 0
        self._state = "idle"
        self._lost = False

    @property
    def current_press(self) -> HoldPress | None:
        """The cancellation state of the latest hold, when one has started."""
        with self._lock:
            return self._press

    @property
    def lost(self) -> bool:
        """True when the tap was permanently lost after it was installed."""
        with self._lock:
            return self._lost

    def handle(self, kind: str, keycode: int, flags: int, ours: bool = False) -> None:
        """Feed one event. `kind` is "flags", "down" or "up"; `flags` is the event's flags."""
        callback = self._event_callback(kind, keycode, flags, ours, None)
        self._invoke(callback)

    def _event_callback(self, kind: str, keycode: int, flags: int, ours: bool,
                        attempt: int | None) -> Callable[[], None] | None:
        with self._lock:
            if not self._accepts(ours, attempt):
                return None
            if kind == "down" and keycode != self.keycode:
                if self.held:
                    self._mark_chord()
                return None
            if self.modifier:
                if kind != "flags" or keycode != self.keycode:
                    return None
                return self._change(bool(flags & self.mask))
            if keycode == self.keycode and kind in ("down", "up"):
                return self._change(kind == "down")
            return None

    def _accepts(self, ours: bool, attempt: int | None) -> bool:
        if self._lost or ours:
            return False
        if attempt is None:
            return self._state != "stopped"
        return attempt == self._attempt and self._state == "running"

    def _mark_chord(self) -> None:
        self.chord = True
        if self._press is not None:
            self._press.cancel()

    def _change(self, down: bool) -> Callable[[], None] | None:
        """Move to `down` and return the callback for the transition, if any."""
        if down == self.held:
            return None
        self.held = down
        if down:
            self.chord = False
            self._press = HoldPress()
            return self.on_down
        return self.on_up

    def _invoke(self, callback: Callable[[], None] | None) -> None:
        if callback is not None:
            callback()

    def start(self, timeout: float = 2.0) -> bool:
        """Install the tap on a daemon thread. False when it cannot install, times out or is lost."""
        with self._lock:
            if self._lost:
                return False
            if self._state in ("starting", "running"):
                return self._state == "running" and self.ok
            attempt, ready = self._begin_attempt()

        threading.Thread(target=self._run, kwargs={"attempt": attempt, "ready": ready},
                         name="hold-key", daemon=True).start()

        if not ready.wait(timeout):
            self._abort_start(attempt, ready)
            return False

        with self._lock:
            if self._lost or self._state != "running":
                return False
            return self.ok

    def stop(self) -> None:
        """Cancel the active press, release the key and end the tap's run loop."""
        with self._lock:
            if self._lost or self._state == "stopped":
                return
            self._state = "stopped"
            self.ok = False
            callback = self._cancel_press()
            stop_loop, self._unloop = self._unloop, None
            self._ready.set()

        try:
            self._invoke(callback)
        finally:
            if stop_loop is not None:
                stop_loop()

    def _cancel_press(self) -> Callable[[], None] | None:
        if self._press is not None:
            self._press.cancel()
        if not self.held:
            return None
        self.held = False
        return self.on_up

    def _begin_attempt(self) -> tuple[int, threading.Event]:
        self._attempt += 1
        ready = threading.Event()
        self._ready = ready
        self._state = "starting"
        self.ok = False
        self._unloop = None
        return self._attempt, ready

    def _abort_start(self, attempt: int, ready: threading.Event) -> None:
        with self._lock:
            if self._attempt != attempt:
                return
            if self._state in ("starting", "running") and not self._lost:
                self._state = "aborted"
                self.ok = False
                stop_loop, self._unloop = self._unloop, None
            else:
                stop_loop = None
            ready.set()

        if stop_loop is not None:
            stop_loop()

    def _run(self, platform: ModuleType | None = None, attempt: int | None = None,
             ready: threading.Event | None = None) -> None:
        if attempt is None or ready is None:
            with self._lock:
                if self._lost or self._state in ("starting", "running"):
                    return
                attempt, ready = self._begin_attempt()

        bridge = self._resolve_bridge(platform)
        self._execute(attempt, ready, bridge)

    def _resolve_bridge(self, platform: ModuleType | None) -> "HoldBridge":
        if platform is not None:
            from .host.hold import ModuleHoldBridge
            return ModuleHoldBridge(platform)

        if self._bridge is None:
            from .host.hold import MacHoldBridge
            return MacHoldBridge()

        if hasattr(self._bridge, "run"):
            return self._bridge

        from .host.hold import ModuleHoldBridge
        return ModuleHoldBridge(self._bridge)

    def _execute(self, attempt: int, ready: threading.Event, bridge: "HoldBridge") -> None:
        try:
            bridge.run(
                lambda kind, keycode, flags, ours: self._dispatch(attempt, kind, keycode, flags, ours),
                lambda: self._fail_closed(attempt, ready),
                lambda stop_loop: self._activate(attempt, ready, stop_loop),
                lambda: self._is_cancelled(attempt),
            )
        except Exception:  # a failed tap loop must not leave the key held
            self._fail_closed_if_running(attempt, ready)
        finally:
            self._finish(attempt, ready)

    def _activate(self, attempt: int, ready: threading.Event,
                  stop_loop: Callable[[], None]) -> bool:
        with self._lock:
            if self._lost or attempt != self._attempt or self._state != "starting":
                return False
            self._state = "running"
            self.ok = True
            self._unloop = stop_loop
            ready.set()
            return True

    def _is_cancelled(self, attempt: int) -> bool:
        with self._lock:
            if self._lost or attempt != self._attempt:
                return True
            return self._state not in ("starting", "running")

    def _dispatch(self, attempt: int, kind: str, keycode: int, flags: int, ours: bool) -> None:
        callback = self._event_callback(kind, keycode, flags, ours, attempt)
        self._invoke(callback)

    def _fail_closed_if_running(self, attempt: int, ready: threading.Event) -> None:
        with self._lock:
            should_lose = (not self._lost and attempt == self._attempt
                           and self._state == "running")
        if should_lose:
            self._fail_closed(attempt, ready)

    def _fail_closed(self, attempt: int, ready: threading.Event | None = None) -> None:
        with self._lock:
            if attempt != self._attempt:
                if ready is not None:
                    ready.set()
                return
            if self._lost:
                self._ready.set()
                if ready is not None:
                    ready.set()
                return
            if self._state == "stopped":
                if ready is not None:
                    ready.set()
                self._ready.set()
                return
            self._lost = True
            self.ok = False
            self._state = "lost"
            callback = self._cancel_press()
            stop_loop, self._unloop = self._unloop, None
            if ready is not None:
                ready.set()
            self._ready.set()

        try:
            if stop_loop is not None:
                stop_loop()
        finally:
            if callback is not None:
                callback()

    def _finish(self, attempt: int, ready: threading.Event) -> None:
        with self._lock:
            current = attempt == self._attempt
            should_lose = current and self._state == "running" and not self._lost
            if current and self._state == "starting":
                self._state = "failed"
                self.ok = False

        if should_lose:
            self._fail_closed(attempt, ready)

        ready.set()
        if attempt == self._attempt:
            self._ready.set()
