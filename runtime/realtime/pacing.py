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

    def should_send(self, picture: bytes, is_user_speaking: bool, screen_changed: bool) -> bool:
        """Whether to send this picture: at most the named rate while the user speaks, at once
        after an action changed the screen, and never the same picture twice."""
        if signature(picture) == self._last_signature:
            return False
        if screen_changed:
            return True
        if not is_user_speaking:
            return False
        return not self.is_too_soon()

    def is_too_soon(self) -> bool:
        """Whether the named rate has not yet passed since the last picture was sent."""
        return self._clock() - self._last_sent_at < self._minimum_gap_in_seconds

    def note_sent(self, picture: bytes) -> None:
        """Remember the picture that was sent, and when."""
        self._last_signature = signature(picture)
        self._last_sent_at = self._clock()
