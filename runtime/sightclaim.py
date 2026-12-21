from __future__ import annotations

from collections.abc import Callable
from enum import Enum
from threading import Lock
from typing import TYPE_CHECKING, Protocol

from .perception.turn import VisualTurn
from .picturescreen import PictureScreen

if TYPE_CHECKING:
    from .snapshot import Snapshot
    from .look import Picture, PictureRequest


class _Watch(Protocol):
    def changed_since(self, mark: int) -> bool: ...


class _PictureFuture(Protocol):
    def done(self) -> bool: ...

    def result(self, timeout: float | None = ...) -> Picture | None: ...


Ahead = tuple[_PictureFuture, tuple[_Watch, int]]


class _Status(Enum):
    OPEN = "open"
    CLAIMED = "claimed"
    CLOSED = "closed"


class SightClaim:
    def __init__(self, picture_request: PictureRequest, stopped: Callable[[], bool] = lambda: False) -> None:
        self._picture_request = picture_request
        self._lock = Lock()
        self._ahead: Ahead | None = None
        self._status = _Status.OPEN
        self._reusable = False
        self._expired = False
        self.observation = VisualTurn(lambda: not self.is_active or stopped())

    @property
    def ahead(self) -> Ahead | None:
        """The picture prepared for this command, still unread."""
        with self._lock:
            return self._ahead

    @property
    def is_active(self) -> bool:
        """Whether this command may still finish work, including a claimed picture."""
        with self._lock:
            return self._status is not _Status.CLOSED

    @property
    def is_claimed(self) -> bool:
        """Whether this command's prepared picture was already consumed."""
        with self._lock:
            return self._status is _Status.CLAIMED

    @property
    def is_reusable(self) -> bool:
        """Whether a claimed picture was accepted, so its read may be reused without it."""
        with self._lock:
            return self._status is _Status.CLAIMED and self._reusable

    @property
    def is_expired(self) -> bool:
        """Whether waiting for this command's picture already timed out."""
        with self._lock:
            return self._expired

    def set_ahead(self, ahead: Ahead | None) -> None:
        """Keep the picture prepared for this command, unless it is closed."""
        with self._lock:
            if self._status is not _Status.CLOSED:
                self._ahead = ahead

    def take_ahead(self) -> Ahead | None:
        """Take the prepared picture once, unless this command is closed."""
        with self._lock:
            if self._status is _Status.CLOSED:
                return None
            ahead, self._ahead = self._ahead, None
            return ahead

    def mark_expired(self) -> None:
        """Remember that waiting for this command's picture timed out."""
        with self._lock:
            if self._status is _Status.OPEN:
                self._expired = True

    def claim(self, snapshot: Snapshot, picture: Picture | None) -> bool:
        """Consume this command's picture once, only while it is open and current."""
        if picture is None:
            return False
        with self._lock:
            if self._status is not _Status.OPEN:
                return False
            self._status = _Status.CLAIMED

        accepted = self._picture_request.ok_to_send(snapshot, picture)
        if accepted and isinstance(getattr(self._picture_request, "screen", None), PictureScreen):
            self.observation.begin(self._picture_request.screen, snapshot, picture.observation)

        with self._lock:
            if self._status is _Status.CLOSED:
                return False
            self._reusable = accepted
            return accepted

    def close(self) -> None:
        """Close this command's sight state: nothing more is claimed or delivered."""
        with self._lock:
            self._status = _Status.CLOSED
            self._ahead = None
            self._reusable = False
