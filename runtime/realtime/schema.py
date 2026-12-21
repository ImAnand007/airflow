from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from .codes import LIVE_CONNECTION
from .enums import EventKind


class RealtimeError(Exception):
    def __init__(self, message: str, code: str = LIVE_CONNECTION) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: Mapping[str, object]


@dataclass(frozen=True)
class RealtimeEvent:
    kind: EventKind
    text: str = ""
    audio: bytes = b""
    call_id: str = ""
    tool: str = ""
    arguments: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class SessionSetup:
    instructions: str
    tools: Sequence[ToolSpec]
    language: str = ""
    speaks: bool = True


@runtime_checkable
class RealtimeBackend(Protocol):
    name: str
    input_rate: int
    output_rate: int

    def open(self, setup: SessionSetup) -> None:
        """Connect and configure the session. Raises RealtimeError when it cannot."""
        ...

    def send_audio(self, pcm16: bytes) -> None:
        """Send microphone audio: 16-bit mono PCM at `input_rate`."""
        ...

    def send_picture(self, jpeg: bytes) -> None:
        """Send the newest screen picture."""
        ...

    def send_text(self, text: str) -> None:
        """Send typed user text or a runtime note as a user turn."""
        ...

    def answer_tool(self, call_id: str, result: str) -> None:
        """Return a tool result and let the model continue."""
        ...

    def cancel_response(self) -> None:
        """Stop the reply in progress, used when the user talks over it."""
        ...

    def poll(self, timeout_in_seconds: float) -> list[RealtimeEvent]:
        """Return the events received so far, waiting at most the timeout for the first."""
        ...

    def close(self) -> None:
        """Close the session. Never raises."""
        ...


@runtime_checkable
class AudioOut(Protocol):
    def play(self, pcm16: bytes, rate: int) -> None:
        """Queue 16-bit mono PCM for playback without blocking."""
        ...

    def stop(self) -> None:
        """Drop queued audio and go silent at once."""
        ...


@runtime_checkable
class Speaker(Protocol):
    def say(self, text: str, language: str) -> None:
        """Speak a short reply on this device without blocking."""
        ...

    def stop(self) -> None:
        """Stop speaking at once."""
        ...
