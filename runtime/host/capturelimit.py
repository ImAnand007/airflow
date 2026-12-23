from __future__ import annotations

import queue
import threading
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext

LONGEST_CAPTURE_IN_SECONDS = 2.0
THREAD_NAME = "airflow-capture"
GRAPHICS_OF_A_CAPTURE = ("CGWindowListCreateImage", "CGWindowListCopyWindowInfo", "CGRectNull", "CGRectMake",
                         "kCGWindowListOptionIncludingWindow", "kCGWindowImageBoundsIgnoreFraming",
                         "kCGWindowImageBestResolution")

Capture = Callable[[], object | None]
Pool = Callable[[], AbstractContextManager[object]]


def autorelease_pool() -> AbstractContextManager[object]:
    """What lets go of all that macOS makes on its way to a picture, which a thread that goes on would keep for good."""
    import objc

    return objc.autorelease_pool()


class Capturer:
    def __init__(self, pool: Pool) -> None:
        """A thread that takes one picture after another: the first one of a new thread takes some milliseconds more."""
        self._pool = pool
        self._asked: queue.SimpleQueue[tuple[Capture, queue.SimpleQueue]] = queue.SimpleQueue()
        threading.Thread(target=self._serve, name=THREAD_NAME, daemon=True).start()

    def ask(self, capture: Capture) -> queue.SimpleQueue:
        """Where the picture, or what went wrong, will come."""
        answer: queue.SimpleQueue = queue.SimpleQueue()
        self._asked.put((capture, answer))

        return answer

    def _serve(self) -> None:
        while True:
            capture, answer = self._asked.get()
            try:
                answer.put((self._taken(capture), None))
            except Exception as error:  # noqa: BLE001  told to the thread that asked
                answer.put((None, error))
            del capture, answer

    def _taken(self, capture: Capture) -> object | None:
        with self._pool():
            return capture()


class CaptureLimit:
    def __init__(self, longest_in_seconds: float = LONGEST_CAPTURE_IN_SECONDS, pool: Pool = nullcontext) -> None:
        """Keep a capture that the system holds from holding whoever asked for it.

        While another program takes pictures of a window in the same way, macOS answers neither for 30 seconds.
        """
        self._longest_in_seconds, self._pool = longest_in_seconds, pool
        self._lock = threading.Lock()
        self._free: list[Capturer] = []
        self._held: list[tuple[Capturer, queue.SimpleQueue]] = []

    def take(self, capture: Capture) -> object | None:
        """The picture, or None when it did not come in time or an earlier one is still held."""
        capturer = self._capturer()
        if capturer is None:
            return None

        answer = capturer.ask(capture)
        try:
            picture, error = answer.get(timeout=self._longest_in_seconds)
        except queue.Empty:
            with self._lock:
                self._held.append((capturer, answer))
            return None

        with self._lock:
            self._free.append(capturer)
        if error is not None:
            raise error

        return picture

    def _capturer(self) -> Capturer | None:
        """One that is free, a new one when all are busy, or None while the system holds any of them."""
        with self._lock:
            self._free += [capturer for capturer, answer in self._held if not answer.empty()]
            self._held = [held for held in self._held if held[0] not in self._free]
            if self._held:
                return None

            return self._free.pop() if self._free else Capturer(self._pool)


class GraphicsLoader:
    def __init__(self) -> None:
        """Look the names of a capture up once: two threads that ask a lazy module for one first break each other."""
        self._lock = threading.Lock()
        self._is_ready = False

    def ready(self, graphics: object) -> object:
        """The same module, with every name a capture uses already found."""
        with self._lock:
            if not self._is_ready:
                for name in GRAPHICS_OF_A_CAPTURE:
                    getattr(graphics, name)
                self._is_ready = True

        return graphics


captures = CaptureLimit(pool=autorelease_pool)
graphics_loader = GraphicsLoader()
