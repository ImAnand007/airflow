from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from .desktopstate.schema import NotificationMetadata, ObservedNotification

if TYPE_CHECKING:
    from .host.axobserver import MakeStream

MAX_PENDING = 128
STOP_SLICE_S = 0.02


NOTIFICATIONS = ("AXLoadComplete", "AXLayoutComplete", "AXFocusedWindowChanged", "AXTitleChanged",
                 "AXWindowCreated", "AXFocusedUIElementChanged", "AXMainWindowChanged", "AXSheetCreated",
                 "AXUIElementDestroyed", "AXCreated", "AXLayoutChanged", "AXValueChanged",
                 "AXWindowMoved", "AXWindowResized", "AXSelectedChildrenChanged",
                 "AXSelectedRowsChanged", "AXSelectedColumnsChanged", "AXSelectedTextChanged")


def _default_metadata(element: object, notification: str) -> NotificationMetadata:
    try:
        from .host.axevents import describe_element
        return describe_element(element, notification)
    except Exception:  # metadata enrichment is optional and must never break notifications
        return NotificationMetadata()


def _default_make_stream() -> MakeStream:
    from .host import axobserver
    return axobserver.make_observer


class Observer:
    """Accessibility notifications for one process on a daemon run loop."""

    def __init__(
        self,
        pid: int,
        names: Sequence[str] = NOTIFICATIONS,
        describe: Callable[[object, str], NotificationMetadata] | None = None,
        clock: Callable[[], float] = time.monotonic,
        make_stream: MakeStream | None = None,
    ) -> None:
        self.pid = int(pid)
        self.names = tuple(names)
        self._describe = describe
        self._clock = clock
        self._make_stream = make_stream
        self._cond = threading.Condition()
        self._pending: deque[str] = deque(maxlen=MAX_PENDING)
        self._listeners: list[Callable[[ObservedNotification], None]] = []
        self._loss_listeners: list[Callable[[], None]] = []
        self._stream = None
        self._generation = 0
        self._lost_generation: int | None = None
        self.alive = False
        self.heard = 0
        self.last_at = 0.0

    def on_notification(self, listener: Callable[[ObservedNotification], None]) -> None:
        """Register a listener for structured notifications with metadata."""
        if not callable(listener):
            raise ValueError("listener must be callable")
        with self._cond:
            self._listeners.append(listener)

    def on_loss(self, listener: Callable[[], None]) -> None:
        """Register a listener called once when the native observer stops unexpectedly."""
        if not callable(listener):
            raise ValueError("listener must be callable")
        with self._cond:
            self._loss_listeners.append(listener)

    def _metadata(self, element: object, notification: str) -> NotificationMetadata:
        describe = self._describe or _default_metadata
        try:
            metadata = describe(element, notification)
        except Exception:  # a failed metadata read is no metadata, never a lost event
            return NotificationMetadata()
        return metadata if isinstance(metadata, NotificationMetadata) else NotificationMetadata()

    def _receive(self, generation: int, element: object, notification: str) -> None:
        with self._cond:
            if generation != self._generation or self._lost_generation == generation:
                return
        self._callback(None, element, notification, None)

    def _callback(self, observer: object, element: object, notification: object,
                  refcon: object) -> None:
        name = str(notification)
        at = self._clock()
        metadata = self._metadata(element, name)
        observed = ObservedNotification(self.pid, name, at, metadata)
        with self._cond:
            self._pending.append(name)
            self.heard += 1
            self.last_at = at
            for listener in tuple(self._listeners):
                try:
                    listener(observed)
                except Exception:  # listener crosses an injected boundary
                    continue
            self._cond.notify_all()

    def _lost(self, generation: int) -> None:
        with self._cond:
            if generation != self._generation or self._lost_generation == generation:
                return
            self._lost_generation = generation
            self._stream = None
            self.alive = False
            self._cond.notify_all()
            listeners = tuple(self._loss_listeners)
        for listener in listeners:
            try:
                listener()
            except Exception:  # listener crosses an injected boundary
                continue

    def start(self) -> bool:
        """Register the notifications and start the run loop. False when AX is unavailable."""
        with self._cond:
            if self.alive:
                return True
            self._generation += 1
            generation = self._generation
            self._lost_generation = None
            self._stream = None
            self.alive = False
        factory = self._make_stream or _default_make_stream()
        try:
            stream = factory(
                self.pid,
                self.names,
                lambda element, name: self._receive(generation, element, name),
                lambda: self._lost(generation),
            )
        except Exception:  # noqa: BLE001 - a factory that cannot build a stream is unavailable
            return False
        with self._cond:
            self._stream = stream
        try:
            started = bool(stream.start())
        except Exception:  # noqa: BLE001 - a stream that cannot start is unavailable
            started = False
        if not started:
            with self._cond:
                if self._stream is stream:
                    self._stream = None
            return False
        with self._cond:
            if self._generation != generation or self._lost_generation == generation:
                self.alive = False
                return False
            self.alive = True
            return True

    def wait(self, timeout_s: float) -> str | None:
        """The next notification while it arrives within `timeout_s`, else None."""
        timeout_s = max(0.0, timeout_s)
        if not self.alive:
            time.sleep(timeout_s)
            return None
        with self._cond:
            if not self._pending:
                self._cond.wait(timeout_s)
            return self._pending.popleft() if self._pending else None

    def wait_change(
        self,
        mark: int,
        timeout_s: float,
        stopped: Callable[[], bool] | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> bool:
        """Block on notifications until one arrives after `mark`, timeout or stop.

        The condition variable wakes the caller as soon as a notification arrives. When
        the wait times out without moving the observer clock, an injected `sleep`
        reports the elapsed time to the caller.
        """
        duration = _duration(timeout_s)
        before = self._clock()
        changed = self._wait_native(mark, duration, stopped)
        is_stopped = stopped is not None and _stopped_safely(stopped)
        if sleep is not None and not changed and self.alive and not is_stopped and self._clock() <= before:
            sleep(duration)
        return changed

    def _wait_native(self, mark: int, timeout_s: float,
                     stopped: Callable[[], bool] | None = None) -> bool:
        with self._cond:
            if self.heard > mark:
                return True
            if not self.alive:
                return False
            deadline = time.monotonic() + timeout_s
            while self.heard <= mark and self.alive:
                if stopped is not None and _stopped_safely(stopped):
                    return False
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._cond.wait(remaining if stopped is None else min(remaining, STOP_SLICE_S))
            return self.heard > mark

    def stop(self) -> None:
        """Stop the run loop and forget the observer; safe to call more than once."""
        with self._cond:
            stream = self._stream
            self._generation += 1
            self._stream = None
            self.alive = False
            self._listeners.clear()
            self._loss_listeners.clear()
            self._cond.notify_all()
        if stream is not None:
            try:
                stream.stop()
            except Exception:  # noqa: BLE001 - stopping an already lost stream is harmless
                pass


def _stopped_safely(stopped: Callable[[], bool]) -> bool:
    try:
        return bool(stopped())
    except Exception:  # a failing stop callback is treated as a stop request
        return True


def _duration(timeout_s: object) -> float:
    try:
        value = float(timeout_s)
    except (TypeError, ValueError):
        return 0.0
    if value != value or value in (float("inf"), float("-inf")):
        return 0.0
    return max(0.0, value)
