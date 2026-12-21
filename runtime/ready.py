from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

from .desktopstate.schema import NotificationMetadata, ObservedNotification

MAX_PENDING = 128
STOP_SLICE_S = 0.02


def fingerprint(snapshot) -> tuple:
    """A hashable summary that is equal for two reads of a screen that means the same."""
    app = snapshot.app or {}
    elements = snapshot.elements
    pairs = tuple((e.kind, e.label) for e in elements[:60])
    import hashlib

    return (
        app.get("bundle_id", ""),
        snapshot.window,
        len(elements),
        sum(1 for e in elements if e.in_web),
        hashlib.blake2b(repr(pairs).encode("utf-8"), digest_size=8).hexdigest(),
    )


def wait_stable(sample, timeout_s=4.0, interval_s=0.12, need=2, accept=None,
                clock=time.monotonic, sleep=time.sleep, wake=None, stopped=None) -> dict:
    """Read until `need` reads in a row agree, or time runs out."""
    start = clock()
    deadline = start + max(0.0, timeout_s)
    waiter = wake or sleep
    last = None
    prev = None
    streak = 0
    samples = 0
    while True:
        if stopped is not None and stopped():
            break
        if samples and clock() >= deadline:
            break
        read_at = clock()
        last = sample()
        samples += 1
        fp = fingerprint(last)
        streak = streak + 1 if fp == prev else 1
        prev = fp
        if streak >= need and (accept is None or accept(last)):
            return {"stable": True, "ms": round((clock() - start) * 1000.0, 1),
                    "samples": samples, "last": last}
        now = clock()
        if now >= deadline:
            break
        delay = min(max(0.0, read_at + interval_s - now), deadline - now)
        if delay > 0:
            waiter(delay)
    return {"stable": False, "ms": round((clock() - start) * 1000.0, 1),
            "samples": samples, "last": last}


def has_content(snapshot, min_web: int) -> bool:
    """Whether a read of a page has something to act on."""
    return bool(snapshot.scope) or sum(1 for e in snapshot.elements if e.in_web) >= min_web


def wait_page(reader, capture, timeout_s=6.0, min_web=1, **kw) -> dict:
    """Wait until the page in front has content and has stopped filling in."""
    def sample():
        return capture(reader)

    def accept(snapshot):
        return has_content(snapshot, min_web)

    out = wait_stable(sample, timeout_s=timeout_s, accept=accept, **kw)
    out["snapshot"] = out["last"]
    return out


def wait_change(reader, capture, before, timeout_s=2.5, **kw) -> dict:
    """Wait until the screen has changed from `before` and settled again."""
    def sample():
        return capture(reader)

    out = wait_stable(sample, timeout_s=timeout_s,
                      accept=lambda snapshot: fingerprint(snapshot) != before, **kw)
    out["changed"] = out["stable"]
    return out


NOTIFICATIONS = ("AXLoadComplete", "AXLayoutComplete", "AXFocusedWindowChanged", "AXTitleChanged",
                 "AXWindowCreated", "AXFocusedUIElementChanged", "AXMainWindowChanged", "AXSheetCreated",
                 "AXUIElementDestroyed", "AXCreated", "AXLayoutChanged", "AXValueChanged",
                 "AXWindowMoved", "AXWindowResized", "AXSelectedChildrenChanged",
                 "AXSelectedRowsChanged", "AXSelectedColumnsChanged", "AXSelectedTextChanged")


def _closure(AS, fn):
    """Wrap a callback the way pyobjc accepts, falling back for fakes."""
    try:
        import objc
        return objc.callbackFor(AS.AXObserverCreate)(fn)
    except Exception:  # noqa: BLE001  not pyobjc means a test or non-Mac stand-in
        return fn


def _ax_modules():
    """ApplicationServices and CoreFoundation, imported on demand."""
    import ApplicationServices as AS
    import CoreFoundation as CF
    return AS, CF


def _pair(result):
    """Accept pyobjc's (error, value) pair or a bare error."""
    if isinstance(result, tuple):
        if len(result) >= 2:
            return result[0], result[1]
        if len(result) == 1:
            return result[0], None
    return result, None


def _default_metadata(element: object, notification: str) -> NotificationMetadata:
    try:
        from .host.axevents import describe_element
        return describe_element(element, notification)
    except Exception:  # metadata enrichment is optional and must never break notifications
        return NotificationMetadata()


class Observer:
    """Accessibility notifications for one process on a daemon run loop."""

    def __init__(self, pid, names=NOTIFICATIONS, describe=None, clock=time.monotonic):
        self.pid = int(pid)
        self.names = tuple(names)
        self._describe = describe
        self._clock = clock
        self._observer = None
        self._source = None
        self._app = None
        self._thread = None
        self._stop = threading.Event()
        self._cond = threading.Condition()
        self._pending: deque[str] = deque(maxlen=MAX_PENDING)
        self._listeners: list[Callable[[ObservedNotification], None]] = []
        self._heard = None
        self.heard = 0
        self.last_at = 0.0

    def on_notification(self, listener: Callable[[ObservedNotification], None]) -> None:
        """Register a listener for structured notifications with metadata."""
        if not callable(listener):
            raise ValueError("listener must be callable")
        with self._cond:
            self._listeners.append(listener)

    def _metadata(self, element: object, notification: str) -> NotificationMetadata:
        describe = self._describe or _default_metadata
        try:
            metadata = describe(element, notification)
        except Exception:  # a failed metadata read is no metadata, never a lost event
            return NotificationMetadata()
        return metadata if isinstance(metadata, NotificationMetadata) else NotificationMetadata()

    def _callback(self, observer, element, notification, refcon):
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

    def start(self) -> bool:
        """Register the notifications and start the run loop. False when AX is unavailable."""
        try:
            AS, CF = _ax_modules()
            app = AS.AXUIElementCreateApplication(self.pid)

            def heard(observer, element, notification, refcon):
                self._callback(observer, element, notification, refcon)

            self._heard = _closure(AS, heard)
            err, observer = _pair(AS.AXObserverCreate(self.pid, self._heard, None))
            if err or observer is None:
                return False
            added = 0
            for name in self.names:
                error, _ = _pair(AS.AXObserverAddNotification(observer, app, name, None))
                if error == 0:
                    added += 1
                elif int(error) in (-25207, -25209):
                    continue
                else:
                    return False
            if not added:
                return False
            source = AS.AXObserverGetRunLoopSource(observer)
            if source is None:
                return False
        except Exception:
            return False
        self._observer, self._source = observer, source
        self._app = app
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, args=(CF, source),
                                        name="freefall-ax-observer", daemon=True)
        self._thread.start()
        return True

    def _run(self, CF, source):
        try:
            loop = CF.CFRunLoopGetCurrent()
            CF.CFRunLoopAddSource(loop, source, CF.kCFRunLoopDefaultMode)
            while not self._stop.is_set():
                CF.CFRunLoopRunInMode(CF.kCFRunLoopDefaultMode, 0.1, False)
            CF.CFRunLoopRemoveSource(loop, source, CF.kCFRunLoopDefaultMode)
        except Exception:
            pass

    def wait(self, timeout_s) -> str | None:
        """The next notification while it arrives within `timeout_s`, else None."""
        timeout_s = max(0.0, timeout_s)
        if self._observer is None:
            time.sleep(timeout_s)
            return None
        with self._cond:
            if not self._pending:
                self._cond.wait(timeout_s)
            return self._pending.popleft() if self._pending else None

    def wait_change(self, mark: int, timeout_s: float, stopped=None) -> bool:
        """Block on native notifications until one arrives after `mark`, timeout or stop."""
        timeout_s = _duration(timeout_s)
        with self._cond:
            if self.heard > mark:
                return True
            if self._observer is None:
                return False
            deadline = self._clock() + timeout_s
            while self.heard <= mark and self._observer is not None:
                if stopped is not None and _stopped_safely(stopped):
                    return False
                remaining = deadline - self._clock()
                if remaining <= 0:
                    return False
                self._cond.wait(remaining if stopped is None else min(remaining, STOP_SLICE_S))
            return self.heard > mark

    def stop(self) -> None:
        """Stop the run loop and forget the observer; safe to call more than once."""
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=0.5)
        with self._cond:
            self._listeners.clear()
            self._observer = None
            self._source = None
            self._app = None
            self._thread = None
            self._cond.notify_all()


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
