from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Protocol

NotificationSink = Callable[[object, str], None]
LossSink = Callable[[], None]
ModuleLoader = Callable[[], tuple[object, object]]


class ObserverStream(Protocol):
    def start(self) -> bool: ...

    def stop(self) -> None: ...


class MakeStream(Protocol):
    def __call__(
        self,
        pid: int,
        names: tuple[str, ...],
        on_notification: NotificationSink,
        on_loss: LossSink,
    ) -> ObserverStream: ...


def make_observer(
    pid: int,
    names: tuple[str, ...],
    on_notification: NotificationSink,
    on_loss: LossSink,
) -> ObserverStream:
    """Create the macOS accessibility notification stream for one process."""
    return MacObserver(pid, names, on_notification, on_loss)


def _closure(AS: object, callback: Callable[..., None],
             wrap: Callable[[object, Callable[..., None]], object] | None = None) -> object:
    if wrap is not None:
        return wrap(AS.AXObserverCreate, callback)
    try:
        import objc
        return objc.callbackFor(AS.AXObserverCreate)(callback)
    except Exception:  # noqa: BLE001 - a non-pyobjc stand-in accepts a plain function
        return callback


def _ax_modules() -> tuple[object, object]:
    import ApplicationServices as AS
    import CoreFoundation as CF
    return AS, CF


def _pair(result: object) -> tuple[object, object]:
    if isinstance(result, tuple):
        if len(result) >= 2:
            return result[0], result[1]
        if len(result) == 1:
            return result[0], None
    return result, None


class MacObserver:
    def __init__(
        self,
        pid: int,
        names: tuple[str, ...],
        on_notification: NotificationSink,
        on_loss: LossSink,
        modules: ModuleLoader | None = None,
        wrap_callback: Callable[[object, Callable[..., None]], object] | None = None,
    ) -> None:
        self._pid = pid
        self._names = tuple(names)
        self._on_notification = on_notification
        self._on_loss = on_loss
        self._modules = modules
        self._wrap_callback = wrap_callback
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._stopped = False
        self._lost = False
        self._thread: threading.Thread | None = None
        self._observer: object | None = None
        self._source: object | None = None
        self._app: object | None = None
        self._callback: object | None = None

    def start(self) -> bool:
        """Register the native observer and run its loop on a daemon thread."""
        try:
            AS, CF = (self._modules or _ax_modules)()
            app = AS.AXUIElementCreateApplication(self._pid)

            def heard(observer, element, notification, refcon):
                self._deliver(element, str(notification))

            callback = _closure(AS, heard, self._wrap_callback)
            error, observer = _pair(AS.AXObserverCreate(self._pid, callback, None))
            if error or observer is None:
                return False
            if not self._add_notifications(AS, observer, app):
                return False
            source = AS.AXObserverGetRunLoopSource(observer)
            if source is None:
                return False
        except Exception:  # noqa: BLE001 - unavailable accessibility means a deaf stream
            return False

        self._app, self._observer, self._source, self._callback = app, observer, source, callback
        self._stop.clear()
        with self._lock:
            self._stopped = False
            self._lost = False
        self._thread = threading.Thread(
            target=self._run, args=(CF, source), name="freefall-ax-observer", daemon=True
        )
        self._thread.start()
        return True

    def _add_notifications(self, AS: object, observer: object, app: object) -> bool:
        added = 0
        for name in self._names:
            error, _ = _pair(AS.AXObserverAddNotification(observer, app, name, None))
            if error == 0:
                added += 1
                continue
            if int(error) in (-25207, -25209):
                continue
            return False
        return added > 0

    def _deliver(self, element: object, notification: str) -> None:
        if self._stopped:
            return
        self._on_notification(element, notification)

    def _run(self, CF: object, source: object) -> None:
        try:
            loop = CF.CFRunLoopGetCurrent()
            CF.CFRunLoopAddSource(loop, source, CF.kCFRunLoopDefaultMode)
            while not self._stop.is_set():
                CF.CFRunLoopRunInMode(CF.kCFRunLoopDefaultMode, 0.1, False)
            CF.CFRunLoopRemoveSource(loop, source, CF.kCFRunLoopDefaultMode)
        except Exception:  # noqa: BLE001 - a failed run loop is reported as observer loss
            self._report_loss()
            return
        if not self._stopped:
            self._report_loss()

    def _report_loss(self) -> None:
        with self._lock:
            if self._stopped or self._lost:
                return
            self._lost = True
        self._on_loss()

    def stop(self) -> None:
        """Stop the native run loop and forget the observer."""
        with self._lock:
            self._stopped = True
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=0.5)
        with self._lock:
            self._observer = None
            self._source = None
            self._app = None
            self._callback = None
            self._thread = None
