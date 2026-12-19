from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from . import axtree, host, privacy, target
from .axtree import Snapshot
from .binding import Accessibility
from .picturebudget import PictureContext


class Screen(Protocol):
    def is_enabled(self) -> bool: ...

    def read(self) -> Snapshot | None: ...

    def grab(self, context: PictureContext) -> tuple[object, list[float] | None]: ...


class Reader(Protocol):
    ax: Accessibility

    def actual_front(self) -> dict[str, object] | None: ...


@dataclass(frozen=True)
class Captured:
    image: object
    frame: list[float]
    pixels: host.Pixels


@runtime_checkable
class CapturedScreen(Protocol):
    def capture(self, context: PictureContext) -> Captured | None: ...

    def is_safe_text(self, captured: Captured) -> bool: ...


def _pixels() -> host.Pixels:
    return host.current().pixels


@dataclass
class PictureScreen:
    reader: Reader
    consent: Callable[[], bool]
    pixels: Callable[[], host.Pixels] = _pixels

    def is_enabled(self) -> bool:
        """Check consent without touching the screen on text turns."""
        return self.consent()

    def read(self) -> Snapshot | None:
        """Read without a cache and independently verify the actual foreground."""
        front = target.actual_front(self.reader)
        if not front or not front.get("pid") or not front.get("bundle_id"):
            return None

        pixels = self.pixels()
        if not pixels.available():
            return None

        snapshot = axtree.capture(self.reader, app=front, menus=False)
        return snapshot if self._selected(snapshot, pixels) else None

    def _selected(self, source: Snapshot | PictureContext, pixels: host.Pixels) -> tuple[int, list[float]] | None:
        binding = source.binding
        if binding is None or target.window_closed():
            return None

        if isinstance(source, PictureContext):
            pid, bundle = source.pid, source.bundle_id
        else:
            pid, bundle = source.app["pid"], source.app["bundle_id"]

        current = target.actual_front(self.reader)
        if not current or current.get("pid") != pid or current.get("bundle_id") != bundle:
            return None

        if not binding.matches(self.reader.ax, pid):
            return None

        number = target.window_number(self.reader, binding.window)
        pinned = target.current()
        if pinned and (pinned.pid != pid or pinned.window != binding.window or pinned.window_number != number):
            return None

        selected = pixels.window_of(pid)
        if not number or not selected or selected[0] != number:
            return None

        return number, selected[1].copy()

    def capture(self, context: PictureContext) -> Captured | None:
        """Capture the verified window after its pre and post provenance checks."""
        pixels = self.pixels()
        grab_window = getattr(pixels, "grab_window", None)
        if not callable(grab_window):
            return None
        if not self.is_enabled() or not pixels.available():
            return None

        selected = self._selected(context, pixels)
        if not selected:
            return None

        number, frame = selected

        try:
            image = grab_window(number)
        except NotImplementedError:
            return None

        if image is None or not self.is_enabled() or self._selected(context, pixels) != selected:
            return None

        return Captured(image, frame, pixels)

    def is_safe_text(self, captured: Captured) -> bool:
        """Whether the captured frame reads as non-empty, non-sensitive text."""
        words = captured.pixels.read_text(captured.image)
        return bool(words) and not privacy.is_sensitive_text("\n".join(text for text, _ in words))

    def grab(self, context: PictureContext) -> tuple[object, list[float] | None]:
        """Reject sensitive words drawn only in the pixels of the selected window."""
        captured = self.capture(context)
        if captured is None or not self.is_enabled():
            return None, None

        if not self.is_safe_text(captured) or not self.is_enabled():
            return None, None

        return captured.image, captured.frame
