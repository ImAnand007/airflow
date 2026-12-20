from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..frames.gate import ChangeGate
from ..frames.schema import FramePolicy
from ..snapshot import Snapshot

if TYPE_CHECKING:
    from ..host.schema import Host
    from ..picturescreen import Captured, Screen

THUMBNAIL_LONGEST_EDGE_IN_PIXELS = 160
NOT_PICTURED_MESSAGE = "the window in front could not be pictured: no picture is sent this time"
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScreenPictures:
    """The newest picture of the window in front, as JPEG, when the window has changed."""

    read_screen: Callable[[], Snapshot]
    screen: Screen
    policy: FramePolicy
    gate: ChangeGate
    allowed: Callable[[], bool]
    clock: Callable[[], float]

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

        image = _as_pillow_image(captured)
        if image is None:
            _warn_no_picture()
            return None

        thumbnail = grayscale_thumbnail(image, THUMBNAIL_LONGEST_EDGE_IN_PIXELS, self.clock())
        if not self.gate.decide(thumbnail).should_keep:
            return None

        return encode_frame(image, self.policy, thumbnail).jpeg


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
    """Whether the newest screen may go to the model: the person's saved choice, on by default."""
    from .. import preferences

    return preferences.look_always()
