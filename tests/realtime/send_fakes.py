from __future__ import annotations

import threading
import time
from collections.abc import Callable

from runtime.realtime.fake import FakeBackend


class ControlledBackend(FakeBackend):
    """A backend whose sends can block, fail or log what actually reached the provider."""

    def __init__(self, events=()) -> None:
        super().__init__(events)
        self.entered = threading.Event()
        self.release = threading.Event()
        self.blocked_sends = 0
        self.raise_on = ""
        self.log: list[str] = []
        self.turns: list[str] = []

    def begin_turn(self) -> None:
        """Record the start of one provider output turn."""
        self.turns.append("begin")
        self.log.append("begin")

    def flush_turn(self) -> None:
        """Record the end of one provider output turn."""
        self.turns.append("flush")
        self.log.append("flush")

    def send_audio(self, pcm16: bytes) -> None:
        """Record audio after any configured delay or failure."""
        self._cross("audio")
        self.log.append("audio")
        super().send_audio(pcm16)

    def send_picture(self, jpeg: bytes) -> None:
        """Record a picture after any configured delay or failure."""
        self._cross("picture")
        self.log.append("picture")
        super().send_picture(jpeg)

    def send_text(self, text: str) -> None:
        """Record text after any configured delay or failure."""
        self._cross("text")
        self.log.append("text")
        super().send_text(text)

    def answer_tool(self, call_id: str, result: str) -> None:
        """Record a tool answer after any configured delay or failure."""
        self._cross("answer")
        self.log.append(f"answer:{call_id}")
        super().answer_tool(call_id, result)

    def cancel_response(self) -> None:
        """Record a response cancellation after any configured delay or failure."""
        self._cross("cancel")
        self.log.append("cancel")
        super().cancel_response()

    def _cross(self, kind: str) -> None:
        if self.blocked_sends > 0:
            self.blocked_sends -= 1
            self.entered.set()
            self.release.wait(2.0)
        if self.raise_on == kind:
            raise RuntimeError(f"the {kind} send failed")


class MutableClock:
    """A clock the test moves by hand."""

    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def wait_until(predicate: Callable[[], bool], timeout_in_seconds: float = 2.0) -> bool:
    """Wait for a background send to take effect, then report whether it did."""
    deadline = time.monotonic() + timeout_in_seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.002)
    return bool(predicate())
