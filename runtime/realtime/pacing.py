from __future__ import annotations

import hashlib
import time
from collections.abc import Callable

NEVER_SENT = float("-inf")


def signature(picture: bytes) -> str:
    """A short fingerprint of a picture, so the same one is never sent twice."""
    return hashlib.sha256(picture).hexdigest()


class Pacing:
    def __init__(self, minimum_gap_in_seconds: float, clock: Callable[[], float] = time.monotonic) -> None:
        self._minimum_gap_in_seconds = minimum_gap_in_seconds
        self._clock = clock
        self._last_signature = ""
        self._last_sent_at = NEVER_SENT
        self._last_capture_at = NEVER_SENT

    def should_send(self, picture: bytes) -> bool:
        """Whether this picture is one the model has not seen, at least the named rate later.

        Args:
            picture: The newest capture of the window in front.
        """
        if signature(picture) == self._last_signature:
            return False

        return self._clock() - self._last_sent_at >= self._minimum_gap_in_seconds

    def is_too_soon(self) -> bool:
        """Whether the named rate has not yet passed since the last capture."""
        return self._clock() - self._last_capture_at < self._minimum_gap_in_seconds

    def note_capture(self) -> None:
        """Remember when the last capture was attempted."""
        self._last_capture_at = self._clock()

    def note_sent(self, picture: bytes) -> None:
        """Remember the picture that was sent, and when."""
        self._last_signature = signature(picture)
        self._last_sent_at = self._clock()
        self._last_capture_at = self._last_sent_at
