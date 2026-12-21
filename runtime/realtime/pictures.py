from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from ..frames.gate import ChangeGate
from ..frames.schema import FramePolicy
from ..pixels import MAX_WINDOW_NUMBER
from ..snapshot import Snapshot
from .pacing import Pacing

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


@dataclass
class _AuthorizationState:
    lock: threading.Lock = field(default_factory=threading.Lock)
    strict: bool | None = None
    latest: tuple[PictureContext, int, tuple[float, ...]] | None = None


@dataclass(frozen=True)
class _PictureGrant:
    serial: int
    context: PictureContext
    number: int
    frame: tuple[float, ...]


@dataclass(frozen=True)
class PicturePending:
    jpeg: bytes
    grant: _PictureGrant | None


class PictureSends:
    def __init__(self, permission: Callable[[PictureContext, int, Sequence[float]], bool] | None,
                 minimum_gap_in_seconds: float, clock: Callable[[], float]) -> None:
        self._permission = permission
        self._pacing = Pacing(minimum_gap_in_seconds, clock)
        self._lock = threading.Lock()
        self._serial = 0
        self._latest: _PictureGrant | None = None

    def authorize(self, context: PictureContext, number: int, frame: Sequence[float]) -> None:
        """Remember the narrow identity and geometry of the newest frame that may be sent."""
        geometry = tuple(float(value) for value in frame)
        with self._lock:
            self._serial += 1
            self._latest = _PictureGrant(self._serial, context, number, geometry)

    def pending(self, jpeg: bytes) -> PicturePending:
        """Pair one JPEG with the newest grant and consume the grant so it cannot replay."""
        with self._lock:
            grant, self._latest = self._latest, None
        return PicturePending(jpeg, grant)

    def clear(self) -> None:
        """Forget an authorized frame that was never sent after a cancellation."""
        with self._lock:
            self._latest = None

    def can_send(self, pending: PicturePending) -> bool:
        """Whether this picture is still authorized and at least the minimum rate later."""
        with self._lock:
            if not self._pacing.should_send(pending.jpeg):
                return False
        permission = self._permission
        if permission is None:
            return True
        grant = pending.grant
        if grant is None or not self.is_latest(pending):
            return False
        if not permission(grant.context, grant.number, grant.frame):
            return False
        return self.is_latest(pending)

    def is_latest(self, pending: PicturePending) -> bool:
        """Whether no newer frame was authorized since this picture was granted."""
        if self._permission is None:
            return True
        grant = pending.grant
        if grant is None:
            return False
        with self._lock:
            return grant.serial == self._serial

    def mark_sent(self, jpeg: bytes) -> None:
        """Remember what actually left and when, for the send-time rate check."""
        with self._lock:
            self._pacing.note_sent(jpeg)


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
    on_authorize: Callable[[PictureContext, int, Sequence[float]], None] | None = None
    _authorization: _AuthorizationState = field(
        default_factory=_AuthorizationState, repr=False, compare=False)

    def __call__(self) -> bytes | None:
        """A JPEG of the window in front, or None when it may not be taken or has not changed."""
        try:
            return self._picture()
        except Exception:  # A failed capture, conversion or encode must not reach the conversation.
            _warn_no_picture()
            return None

    def _picture(self) -> bytes | None:
        from ..frames.encode import encode_frame, grayscale_thumbnail
        from ..picturebudget import capture_context, strict

        if not self.allowed():
            return None

        checked_strict = strict()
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
        if not self._is_send_authorized(context, captured) or strict() != checked_strict:
            return None
        if not self.gate.decide(thumbnail).should_keep:
            return None
        self._authorize(context, captured, checked_strict)

        return encoded

    def _is_safe_to_send(self, captured: Captured) -> bool:
        return self.screen.is_safe_text(captured)

    def _consent_holds(self) -> bool:
        return self.allowed() and self.screen.is_enabled()

    def is_still_authorized(self, context: PictureContext, number: int,
                            frame: Sequence[float]) -> bool:
        """Recheck consent, strict mode and the exact selection right before sending."""
        from ..picturebudget import strict

        geometry = tuple(float(value) for value in frame)
        with self._authorization.lock:
            authorized_strict = self._authorization.strict
            latest = self._authorization.latest
        if authorized_strict is None or latest != (context, number, geometry):
            return False
        if strict() != authorized_strict:
            return False

        return self._is_send_geometry_authorized(context, number, geometry) and strict() == authorized_strict

    def _authorize(self, context: PictureContext, captured: Captured, checked_strict: bool) -> None:
        geometry = tuple(float(value) for value in captured.frame)
        number = captured.number if captured.number is not None else 0
        with self._authorization.lock:
            self._authorization.strict = checked_strict
            self._authorization.latest = (context, number, geometry)
        if self.on_authorize is not None:
            self.on_authorize(context, number, geometry)

    def _is_send_authorized(self, context: PictureContext, captured: Captured) -> bool:
        return self._is_send_geometry_authorized(context, captured.number, captured.frame)

    def _is_send_geometry_authorized(self, context: PictureContext, number: int | None,
                                     frame: Sequence[float]) -> bool:
        from ..lookidentity import Gate, holds

        if not self._consent_holds():
            return False

        if not _is_valid_window_number(number):
            return False

        gate = Gate(screen=self.screen, is_closed=False, changed=lambda: not self._consent_holds())
        if not holds(context, gate):
            return False

        if not self.screen.is_current(context, (number, list(frame))):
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
