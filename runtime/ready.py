"""Deciding when the screen has finished changing, before reading it again.

After an action the executor has to know when the window or the page has settled: today it
sleeps a fixed time (and a page can take seconds to fill in) or it polls on its own. This
module answers "is it ready?" as early as possible, from the accessibility tree alone.

    fp  = fingerprint(snapshot)                  # cheap summary of what is on screen
    res = wait_stable(lambda: capture(reader))   # read until two reads agree
    res = wait_page(reader, capture)             # ... and the page actually has content
    res = wait_change(reader, capture, fp)       # ... after an action, did anything move?

A snapshot read costs 50-250 ms, so the loops here never read faster than `interval_s` and
never sleep past their deadline. `Observer` is the event-driven path: Apple sends an
accessibility notification when a window or page changes, so a wait can end the moment
something happens instead of waiting out the interval; when notifications are unavailable
`Observer.start()` returns False and `Observer.wait()` just sleeps, so callers need no
special case. pyobjc is imported inside the methods, never at import: this module is
imported by tests and by pure code that never touches Accessibility.
"""
from __future__ import annotations

import hashlib
import threading
import time


def fingerprint(snapshot) -> tuple:
    """A hashable summary that is equal for two reads of a screen that means the same.

    `wait_stable` compares this from one read to the next, so it has to change when the
    screen changes and stay put when only volatile data does. Handles, frames and the text
    of static labels are left out (they move without meaning anything); bundle id and window
    title catch a different app or document, the element and web-element counts catch a page
    filling in, and the hash of the first labels catches a list whose content changed
    without changing its size.
    """
    app = snapshot.app or {}
    elements = snapshot.elements
    pairs = tuple((e.kind, e.label) for e in elements[:60])
    return (
        app.get("bundle_id", ""),
        snapshot.window,
        len(elements),
        sum(1 for e in elements if e.in_web),
        hashlib.blake2b(repr(pairs).encode("utf-8"), digest_size=8).hexdigest(),
    )


def wait_stable(sample, timeout_s=4.0, interval_s=0.12, need=2, accept=None,
                clock=time.monotonic, sleep=time.sleep, wake=None) -> dict:
    """Read until `need` reads in a row agree, or `timeout_s` runs out.

    `sample()` returns a Snapshot (or anything `fingerprint` accepts); reads that are not
    equal to the previous one reset the count. When `accept` is given the screen is only
    "ready" while `accept(snapshot)` is true, so a caller can require a page to have content
    and not merely to have stopped changing.

    The first read happens at once; later reads are spaced by `interval_s` (measured from the
    start of the previous read, so a slow read is never followed by a needless pause) and the
    last wait is trimmed to the deadline, so the call never sleeps past it. `wake(timeout_s)`
    replaces `sleep` when given: it returns as soon as an accessibility notification arrives,
    letting the next read happen before the interval is up. Returns

        {"stable": bool, "ms": float, "samples": int, "last": snapshot}
    """
    start = clock()
    deadline = start + max(0.0, timeout_s)
    waiter = wake or sleep
    last = None
    prev = None
    streak = 0
    samples = 0
    while True:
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
    """Whether a read of a page has something to act on.

    Args:
        snapshot: The read.
        min_web: How many elements of the page count as content.

    Returns:
        True when the page shows at least `min_web` elements, or when a surface on top of its
        window (a sheet, an open menu) was read alone: that surface is what there is to act on.
    """
    return bool(snapshot.scope) or sum(1 for e in snapshot.elements if e.in_web) >= min_web


def wait_page(reader, capture, timeout_s=6.0, min_web=1, **kw) -> dict:
    """Wait until the page in front has content and has stopped filling in.

    `capture` is the read to repeat; being injectable, it is the caller's to configure: pass
    a read that leaves menus out (`functools.partial(axtree.capture, menus=False)`), because
    the menu half of a snapshot is irrelevant to a page and is the expensive half of the
    read. `min_web` is how many web elements the window has to show before it counts as
    loaded (a page that is still fetching shows none). The last read is handed back under
    "snapshot" so the caller does not pay for yet another one.
    """
    def sample():
        return capture(reader)

    def accept(snapshot):
        return has_content(snapshot, min_web)

    out = wait_stable(sample, timeout_s=timeout_s, accept=accept, **kw)
    out["snapshot"] = out["last"]
    return out


def wait_change(reader, capture, before, timeout_s=2.5, **kw) -> dict:
    """Wait until the screen has changed from `before` and settled again.

    `before` is a fingerprint taken just before the action. "changed" is False when nothing
    moved within the time, which is how the caller learns the action had no effect.
    """
    def sample():
        return capture(reader)

    out = wait_stable(sample, timeout_s=timeout_s,
                      accept=lambda snapshot: fingerprint(snapshot) != before, **kw)
    out["changed"] = out["stable"]
    return out


# The notifications that mean "something about this app's windows or page just changed".
NOTIFICATIONS = ("AXLoadComplete", "AXLayoutComplete", "AXFocusedWindowChanged", "AXTitleChanged",
                 "AXWindowCreated", "AXFocusedUIElementChanged", "AXMainWindowChanged", "AXSheetCreated",
                 "AXUIElementDestroyed", "AXCreated", "AXLayoutChanged", "AXValueChanged")


def _closure(AS, fn):
    """`fn` as the kind of callable AXObserverCreate takes. pyobjc refuses a plain Python
    function there ("Callable argument is not a PyObjC closure"), which is why this observer
    never started until 17 Dec 2026: `start` caught the error and answered False. Anything that
    is not pyobjc (a test's stand-in) gets the function as it is."""
    try:
        import objc
        return objc.callbackFor(AS.AXObserverCreate)(fn)
    except Exception:  # noqa: BLE001
        return fn


def _ax_modules():
    """ApplicationServices and CoreFoundation, imported on demand.

    Loading pyobjc is neither free nor possible off a Mac, and this module is imported by
    tests and by pure code, so the import lives here, inside the one call that needs it.
    """
    import ApplicationServices as AS
    import CoreFoundation as CF
    return AS, CF


def _pair(result):
    """pyobjc returns (err, value) for an out-parameter call; be tolerant of a bare error."""
    if isinstance(result, tuple):
        if len(result) >= 2:
            return result[0], result[1]
        if len(result) == 1:
            return result[0], None
    return result, None


class Observer:
    """Accessibility notifications for one process, so a wait can end when something happens.

    Apple's AXObserver delivers a callback on the application's run loop when a registered
    event fires (a page finished loading, a window was created or retitled, focus moved).
    That beats polling a page that takes seconds to fill in. The run loop runs on a daemon
    thread and notifications are queued until `wait` takes one.

    When anything fails (not on macOS, no permission, a pyobjc without these functions)
    `start` returns False and `wait` degrades to a plain sleep that returns None, so a caller
    can always do `observer.start() and observer.wait(t) or sleep(t)` without a special case.
    """

    def __init__(self, pid, names=NOTIFICATIONS):
        self.pid = int(pid)
        self.names = tuple(names)
        self._observer = None
        self._source = None
        self._app = None
        self._thread = None
        self._stop = threading.Event()
        self._cond = threading.Condition()
        self._pending: list[str] = []
        self._heard = None
        self.heard = 0
        self.last_at = 0.0

    def _callback(self, observer, element, notification, refcon):
        with self._cond:
            self._pending.append(str(notification))
            self.heard += 1                              # how many, ever: a reader compares two counts
            self.last_at = time.monotonic()
            self._cond.notify()

    def start(self) -> bool:
        """Register the notifications and start the run loop. False when AX is unavailable."""
        try:
            AS, CF = _ax_modules()
            app = AS.AXUIElementCreateApplication(self.pid)
            def heard(observer, element, notification, refcon):
                self._callback(observer, element, notification, refcon)

            self._heard = _closure(AS, heard)            # kept: the system calls it for as long as we listen
            err, observer = _pair(AS.AXObserverCreate(self.pid, self._heard, None))
            if err or observer is None:
                return False
            added = 0
            for name in self.names:
                error, _ = _pair(AS.AXObserverAddNotification(observer, app, name, None))
                if error == 0:
                    added += 1
                elif int(error) in (-25207, -25209):   # unsupported / already registered: harmless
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
        self._app = app                        # the observer targets this element; keep it alive
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, args=(CF, source),
                                        name="freefall-ax-observer", daemon=True)
        self._thread.start()
        return True

    def _run(self, CF, source):
        """The daemon thread: run AppKit's default run loop in short slices so stop() lands."""
        try:
            loop = CF.CFRunLoopGetCurrent()
            CF.CFRunLoopAddSource(loop, source, CF.kCFRunLoopDefaultMode)
            while not self._stop.is_set():
                CF.CFRunLoopRunInMode(CF.kCFRunLoopDefaultMode, 0.1, False)
            CF.CFRunLoopRemoveSource(loop, source, CF.kCFRunLoopDefaultMode)
        except Exception:
            pass

    def wait(self, timeout_s) -> str | None:
        """The next notification while it arrives within `timeout_s`, else None.

        After a failed `start` this is just a sleep, so callers never have to branch."""
        timeout_s = max(0.0, timeout_s)
        if self._observer is None:
            time.sleep(timeout_s)
            return None
        with self._cond:
            if not self._pending:
                self._cond.wait(timeout_s)
            return self._pending.pop(0) if self._pending else None

    def stop(self) -> None:
        """Stop the run loop and forget the observer; safe to call more than once."""
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=0.5)
        self._observer = None
        self._source = None
        self._app = None
        self._thread = None
