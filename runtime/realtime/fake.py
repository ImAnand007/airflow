from __future__ import annotations

from collections.abc import Sequence

from .schema import RealtimeEvent, SessionSetup


class FakeBackend:
    """A backend scripted with events, used by the tests of every realtime slice."""

    name = "fake"
    input_rate = 24000
    output_rate = 24000

    def __init__(self, events: Sequence[RealtimeEvent] = ()) -> None:
        self._batches: list[list[RealtimeEvent]] = [list(events)] if events else []
        self.setup: SessionSetup | None = None
        self.audio: list[bytes] = []
        self.pictures: list[bytes] = []
        self.texts: list[str] = []
        self.answers: list[tuple[str, str]] = []
        self.cancelled = 0
        self.closed = False

    def queue(self, events: Sequence[RealtimeEvent]) -> None:
        """Add another batch of events for the next poll."""
        self._batches.append(list(events))

    def open(self, setup: SessionSetup) -> None:
        """Remember the session setup the agent opened with."""
        self.setup = setup

    def send_audio(self, pcm16: bytes) -> None:
        """Record microphone audio."""
        self.audio.append(pcm16)

    def send_picture(self, jpeg: bytes) -> None:
        """Record a screen picture."""
        self.pictures.append(jpeg)

    def send_text(self, text: str) -> None:
        """Record typed text."""
        self.texts.append(text)

    def answer_tool(self, call_id: str, result: str) -> None:
        """Record a tool result."""
        self.answers.append((call_id, result))

    def cancel_response(self) -> None:
        """Record that the reply in progress was cancelled."""
        self.cancelled += 1

    def poll(self, timeout_in_seconds: float) -> list[RealtimeEvent]:
        """Return the next scripted batch of events, or nothing when there is none."""
        return self._batches.pop(0) if self._batches else []

    def close(self) -> None:
        """Record that the session was closed."""
        self.closed = True


class FakeAudioOut:
    """An audio device that records what it was asked to play and when it was stopped."""

    def __init__(self) -> None:
        self.played: list[tuple[bytes, int]] = []
        self.stopped = 0

    def play(self, pcm16: bytes, rate: int) -> None:
        """Record queued audio and the rate it was queued at."""
        self.played.append((pcm16, rate))

    def stop(self) -> None:
        """Record that playback was stopped."""
        self.stopped += 1
