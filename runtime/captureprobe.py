from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from . import ground
from .pointerimage import target_size

DEFAULT_REPROBE_INTERVAL_IN_SECONDS = 60.0
# A window with one flat background (a terminal, an empty document) still has a title bar, text
# or a border: a 24 by 24 grid meets them where nine points often landed on the background alone.
SAMPLES_PER_SIDE = 24
SAMPLE_FRACTIONS = tuple(((across + 0.5) / SAMPLES_PER_SIDE, (down + 0.5) / SAMPLES_PER_SIDE)
                         for down in range(SAMPLES_PER_SIDE) for across in range(SAMPLES_PER_SIDE))
CAPTURE_WARNING_KEY = "capture"


class Result(Enum):
    OK = "ok"
    PERMISSION_DENIED = "permission_denied"
    NO_WINDOW = "no_window"
    EMPTY_IMAGE = "empty_image"
    ERROR = "error"


class ScreenPixels(Protocol):
    def available(self) -> bool: ...

    def window_of(self, pid: int) -> tuple[int, list[float]] | None: ...

    def grab(self, pid: int) -> tuple[object | None, list[float] | None]: ...

    def pointer_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None: ...


class ReadFront(Protocol):
    def front(self) -> dict | None: ...


@dataclass(frozen=True)
class Probe:
    result: Result
    ms: float

    @property
    def is_ok(self) -> bool:
        """Whether the front window was captured with visible content."""
        return self.result is Result.OK


def probe(pixels: ScreenPixels, front: object) -> Probe:
    """Whether the front window can really be captured, and how long the check took.

    Args:
        pixels: Host screen pixels, injected so the check runs against a fake in tests.
        front: The front app as the reader reports it ({"pid": ...}), or None.

    Returns:
        The result code and the time in milliseconds. The image is never kept or logged.
    """
    started = time.perf_counter()

    try:
        result = _check(pixels, front)
    except (AttributeError, ImportError, NotImplementedError, OSError, RuntimeError, TypeError, ValueError):
        result = Result.ERROR

    return Probe(result, round((time.perf_counter() - started) * 1e3, 1))


def warning_message(code: str, result: Result) -> str | None:
    """The sentence a person reads when the screen cannot be captured, or None when it is fine."""
    if result is Result.OK:
        return None

    return _capture_words(code)


def start_watch(reader: ReadFront, language: str, on_warning: Callable[[str], None]) -> Watch | None:
    """Start the capture self-test when looking is enabled; None when it is off or unavailable."""
    from . import host, look

    if not look.is_enabled():
        return None

    try:
        pixels = host.current().pixels
    except (AttributeError, ImportError, NotImplementedError, RuntimeError):
        return None

    watch = Watch(pixels, WatchSettings(reader, language, on_warning))
    watch.start()

    return watch


def _check(pixels: ScreenPixels, front: object) -> Result:
    if not pixels.available():
        return Result.PERMISSION_DENIED

    pid = _front_pid(front)
    if pid is None or pixels.window_of(pid) is None:
        return Result.NO_WINDOW

    image, frame = pixels.grab(pid)
    if image is None:
        return Result.EMPTY_IMAGE
    if not ground.is_frame(frame):
        return Result.ERROR

    picture = pixels.pointer_picture(image, frame, target_size(frame))
    if picture is None:
        return Result.ERROR

    colors = _sampled_colors(picture)
    if colors is None:
        return Result.ERROR

    return Result.EMPTY_IMAGE if all(color == colors[0] for color in colors) else Result.OK


def _front_pid(front: object) -> int | None:
    if not isinstance(front, dict):
        return None

    pid = front.get("pid")
    if type(pid) is not int or pid <= 0:
        return None

    return pid


def _sampled_colors(picture: object) -> list[tuple[int, ...]] | None:
    size = getattr(picture, "size", None)
    getpixel = getattr(picture, "getpixel", None)
    if not _is_size(size) or not callable(getpixel):
        return None

    width, height = size

    return [tuple(getpixel((_at(width, across), _at(height, down)))) for across, down in SAMPLE_FRACTIONS]


def _is_size(size: object) -> bool:
    return (isinstance(size, (tuple, list)) and len(size) == 2
            and all(type(value) is int and value > 0 for value in size))


def _at(length: int, fraction: float) -> int:
    return min(length - 1, int(length * fraction))


def _capture_words(code: str) -> str:
    from . import lang

    words = _warnings(lang, code).get(CAPTURE_WARNING_KEY)
    if words:
        return str(words)

    return str(_warnings(lang, "en").get(CAPTURE_WARNING_KEY, ""))


def _warnings(lang: object, code: str) -> dict:
    try:
        return lang.document(code).get("warnings") or {}
    except (KeyError, ValueError):
        return {}


@dataclass(frozen=True)
class WatchSettings:
    reader: ReadFront
    language: str
    on_warning: Callable[[str], None]


class Monitor:
    """Runs the capture probe at most once per interval, so a re-run never turns into a flood."""

    interval_in_seconds = DEFAULT_REPROBE_INTERVAL_IN_SECONDS

    def __init__(self, pixels: ScreenPixels, read_front: Callable[[], object]) -> None:
        self.pixels = pixels
        self.read_front = read_front
        self.clock: Callable[[], float] = time.monotonic
        self.last_run_at: float | None = None

    def due(self) -> bool:
        """Whether the interval since the last probe has passed."""
        if self.last_run_at is None:
            return True

        return self.clock() - self.last_run_at >= self.interval_in_seconds

    def check(self, force: bool = False) -> Probe | None:
        """Probe the screen now, or None when the last probe is still recent and not forced."""
        if not force and not self.due():
            return None

        self.last_run_at = self.clock()

        return probe(self.pixels, self.read_front())


class Watch:
    """Checks capture at start and after a command, warning once when the screen cannot be captured."""

    def __init__(self, pixels: ScreenPixels, settings: WatchSettings) -> None:
        self.monitor = Monitor(pixels, self._front)
        self.settings = settings
        self._warned = ""
        self._seen_picture = False
        self._lock = threading.Lock()

    def start(self) -> None:
        """Check once, off the caller's thread."""
        self._spawn()

    def note(self, kind: str) -> None:
        """React to one command event: remember a picture, or re-check after a command."""
        if kind == "looked":
            self._seen_picture = True
        elif kind == "report":
            self._after_command()

    def _front(self) -> object:
        try:
            return self.settings.reader.front()
        except Exception:  # noqa: BLE001  a front that cannot be read is no window to capture
            return None

    def _after_command(self) -> None:
        seen, self._seen_picture = self._seen_picture, False
        if seen or not self.monitor.due():
            return

        self._spawn()

    def _spawn(self) -> None:
        threading.Thread(target=self.check, name="freefall-capture-probe", daemon=True).start()

    def check(self) -> None:
        """Probe once and warn the client, once per message, when the screen cannot be captured."""
        with self._lock:
            checked = self.monitor.check()
            if checked is None or checked.is_ok:
                return

            message = warning_message(self.settings.language, checked.result)
            if not message or message == self._warned:
                return

            self._warned = message
            self.settings.on_warning(message)
