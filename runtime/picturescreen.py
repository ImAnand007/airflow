from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from . import axtree, host, ocrprivacy, target, targetwindow
from .axtree import Snapshot
from .binding import Accessibility
from .perception.schema import Region
from .picturebudget import PictureContext, strict
from .scope import SHEET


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
    number: int | None = None


@runtime_checkable
class CapturedScreen(Protocol):
    def capture(self, context: PictureContext) -> Captured | None: ...

    def is_safe_text(self, captured: Captured) -> bool: ...


@runtime_checkable
class IdentityScreen(Protocol):
    def identity_holds(self, context: PictureContext) -> bool: ...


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

    def identity_holds(self, context: PictureContext) -> bool:
        """Whether the exact process, window and document are still selected, with targeted calls."""
        return self._selected(context, self.pixels()) is not None

    def has_app_in_front(self, context: PictureContext) -> bool:
        """Whether the app of a picture still answers for the command: quick to ask, and says nothing of its window."""
        current = self._answering(context.pid)

        return bool(current) and (current.get("pid"), current.get("bundle_id")) == (context.pid, context.bundle_id)

    def _selected(self, source: Snapshot | PictureContext, pixels: host.Pixels) -> tuple[int, list[float]] | None:
        binding = source.binding
        if binding is None or target.window_closed():
            return None

        if isinstance(source, PictureContext):
            pid, bundle = source.pid, source.bundle_id
        else:
            pid, bundle = source.app["pid"], source.app["bundle_id"]

        # A command working in a pinned window behind the user's app is pictured there: the window
        # is captured by its number, so it does not have to be the one in front.
        current = self._answering(pid)
        if not current or current.get("pid") != pid or current.get("bundle_id") != bundle:
            return None

        if not binding.matches(self.reader.ax, pid):
            return None

        pinned = target.current()
        if pinned is not None and pinned.pid == pid:
            window, number = targetwindow.window_now(self.reader, pid)
            if window is None or window != binding.window:
                return None
        else:
            number = targetwindow.window_number(self.reader, binding.window)

        selected = pixels.window_of(pid)
        if not number or not selected:
            return None
        is_its_sheet = source.dialog == SHEET and not strict()     # a sheet is a window of its own over the bound one
        if selected[0] != number and not is_its_sheet:
            return None

        return selected[0], selected[1].copy()

    def _answering(self, pid: int) -> dict | None:
        pinned = target.current()
        if pinned is not None and pinned.pid == pid:
            return pinned.application()

        return target.actual_front(self.reader)

    def capture(self, source: Snapshot | PictureContext) -> Captured | None:
        """Capture the verified window after its pre and post provenance checks."""
        pixels = self.pixels()
        grab_window = getattr(pixels, "grab_window", None)
        if not callable(grab_window):
            return None
        if not self.is_enabled() or not pixels.available():
            return None

        selected = self._selected(source, pixels)
        if not selected:
            return None

        number, frame = selected

        try:
            image = grab_window(number)
        except NotImplementedError:
            return None

        if image is None or not self.is_enabled() or self._selected(source, pixels) != selected:
            return None

        return Captured(image, frame, pixels, number)

    def capture_part(self, number: int, part: Region) -> Captured | None:
        """Capture one part of a window that was verified before, for a look that never leaves this Mac.

        Whether the window is still the one in front is for the caller to know: asking that takes longer than the look.
        """
        pixels = self.pixels()
        if not self.is_enabled() or not pixels.available():
            return None

        try:
            image = pixels.grab_window(number, list(part))
        except (AttributeError, NotImplementedError):
            return None

        return Captured(image, list(part), pixels, number) if image is not None else None

    def is_current(self, source: Snapshot | PictureContext, selected: tuple[int, list[float]]) -> bool:
        """Whether the same app, binding, pin, window number and frame are still selected."""
        return self._selected(source, self.pixels()) == selected

    def is_safe_text(self, captured: Captured) -> bool:
        """Whether the captured frame reads as well-formed, non-empty, non-sensitive text.

        While `strict` is off the pixels are not read at all and the frame is allowed: the send
        is still bound to the exact window and checked again before it leaves.

        Args:
            captured: Verified window frame checked on the immutable captured image.

        Returns:
            Whether accurate finds readable safe text and fast finds no sensitive labels.
        """
        if not strict():
            return True

        try:
            accurate = captured.pixels.read_text(captured.image, level="accurate")
        except Exception:  # A failed recognition cannot authorize a send.
            return False

        if not ocrprivacy.has_readable_labels(accurate) or ocrprivacy.has_sensitive_labels(accurate):
            return False

        try:
            fast = captured.pixels.read_text(captured.image, level="fast")
        except Exception:  # A failed recognition cannot authorize a send.
            return False

        return not ocrprivacy.has_sensitive_labels(fast)

    def grab(self, context: PictureContext) -> tuple[object, list[float] | None]:
        """Reject sensitive words drawn only in the pixels of the selected window."""
        captured = self.capture(context)
        if captured is None or not self.is_enabled():
            return None, None

        if not self.is_safe_text(captured) or not self.is_enabled():
            return None, None

        return captured.image, captured.frame
