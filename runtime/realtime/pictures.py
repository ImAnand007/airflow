from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from ..frames.gate import ChangeGate
from ..frames.schema import FramePolicy
from ..pixels import MAX_WINDOW_NUMBER
from ..snapshot import Snapshot

if TYPE_CHECKING:
    from ..host.schema import Host
    from ..picturebudget import PictureContext
    from ..picturescreen import Captured

THUMBNAIL_LONGEST_EDGE_IN_PIXELS = 160
NOT_PICTURED_MESSAGE = "the window in front could not be pictured: no picture is sent this time"
_log = logging.getLogger(__name__)


class PictureProvider(Protocol):
    def is_enabled(self) -> bool: ...

    def read(self) -> Snapshot | None: ...

    def grab(self, context: PictureContext) -> tuple[object, list[float] | None]: ...

    def capture(self, context: PictureContext) -> Captured | None: ...

    def is_safe_text(self, captured: Captured) -> bool: ...

    def is_current(self, context: PictureContext, selected: tuple[int, list[float]]) -> bool: ...


@dataclass(frozen=True)
class ScreenPictures:
    """The newest picture of the window in front, as JPEG, when the window has changed."""

    read_screen: Callable[[], Snapshot]
    screen: PictureProvider
    policy: FramePolicy
    gate: ChangeGate
    allowed: Callable[[], bool]
    clock: Callable[[], float]
    on_capture: Callable[[PictureContext, Captured], None] | None = None

    def __call__(self) -> bytes | None:
        """A JPEG of the window in front, or None when it may not be taken or has not changed."""
        try:
            return self._picture()
        except Exception:  # A failed capture, conversion or encode must not reach the conversation.
            _warn_no_picture()
            return None

    def _picture(self) -> bytes | None:
        from ..frames.encode import encode_frame, grayscale_thumbnail
        from ..picturebudget import capture_context

        if not self.allowed():
            return None

        context = capture_context(self.read_screen())
        if context is None:
            return None

        captured = self.screen.capture(context)
        if captured is None:
            _warn_no_picture()
            return None

        if not self._is_safe_to_send(captured):
            return None

        if not self._consent_holds():
            return None

        if self.on_capture is not None:
            self.on_capture(context, captured)

        image = _as_pillow_image(captured)
        if image is None:
            _warn_no_picture()
            return None

        thumbnail = grayscale_thumbnail(image, THUMBNAIL_LONGEST_EDGE_IN_PIXELS, self.clock())
        if not self.gate.should_keep(thumbnail):
            return None

        encoded = encode_frame(image, self.policy, thumbnail).jpeg
        if not self._is_send_authorized(context, captured):
            return None

        return encoded if self.gate.decide(thumbnail).should_keep else None

    def _is_safe_to_send(self, captured: Captured) -> bool:
        return self.screen.is_safe_text(captured)

    def _consent_holds(self) -> bool:
        return self.allowed() and self.screen.is_enabled()

    def _is_send_authorized(self, context: PictureContext, captured: Captured) -> bool:
        from ..lookidentity import Gate, holds

        if not self._consent_holds():
            return False

        if not _is_valid_window_number(captured.number):
            return False

        gate = Gate(screen=self.screen, is_closed=False, changed=lambda: not self._consent_holds())
        if not holds(context, gate):
            return False

        if not self.screen.is_current(context, (captured.number, captured.frame)):
            return False

        return self._consent_holds()


def _is_valid_window_number(number: int | None) -> bool:
    return type(number) is int and 0 < number <= MAX_WINDOW_NUMBER


def _warn_no_picture() -> None:
    """Say once, in the log, that the window in front could not be pictured this time."""
    _log.warning(NOT_PICTURED_MESSAGE)


def _as_pillow_image(captured: Captured) -> object | None:
    """The captured window as a Pillow picture, made by the host that captured it.

    The macOS host captures a `CGImageRef`, which is not a Pillow picture, so the conversion
    stays behind the host boundary and a host that cannot convert the capture yields no picture.
    """
    from ..pointerimage import target_size

    return captured.pixels.pointer_picture(captured.image, list(captured.frame), target_size(captured.frame))


def screen_pictures(host: Host, reader: object, read_screen: Callable[[], Snapshot]) -> ScreenPictures:
    """The window in front as the look path captures it and the frames encode and gate it."""
    from ..frames.policy import policy_for
    from ..picturescreen import PictureScreen

    policy = policy_for(None)
    screen = PictureScreen(reader, pictures_allowed, pixels=lambda: host.pixels)

    return ScreenPictures(read_screen=read_screen, screen=screen, policy=policy, gate=ChangeGate(policy),
                          allowed=pictures_allowed, clock=time.monotonic)


def pictures_allowed() -> bool:
    """Whether the newest screen may go to the model: looking on and the person's saved choice."""
    from ..picturebudget import always

    return always()
