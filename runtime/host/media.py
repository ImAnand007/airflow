from __future__ import annotations

from typing import Any, Protocol

from ..realtime.schema import AudioOut, Speaker


class Audio(Protocol):
    """The microphone (or a file) as a stream of 16 kHz mono float32 chunks of 80 ms.

    A source is a context manager and an iterator: `with host.audio.mic() as src: for chunk in
    src: ...`. Audio never leaves the machine. An implementation must block until the next
    chunk is ready.
    """

    def mic(self, device: Any = None) -> Any:
        """The default input device as a stream of chunks."""

    def file_source(self, path: str, realtime: bool = True, tail_s: float = 1.5) -> Any:
        """A wav file as chunks, at real-time speed by default, followed by `tail_s` of silence."""


class Voice(Protocol):
    """Spoken output on this device: a short reply, or realtime audio as it arrives.

    Both stay on the machine: nothing the user hears is sent anywhere. `speaker` synthesizes a
    short reply in a language and picks an installed voice for it, falling back to the system
    voice; `audio_out` plays 16-bit mono PCM from a realtime model without blocking; `voices`
    lists the language codes of the installed voices. A host whose platform cannot synthesize or
    play returns an object whose `say` or `play` does nothing, never raises.
    """

    def speaker(self) -> Speaker:
        """A synthesizer for short spoken replies."""

    def audio_out(self) -> AudioOut:
        """A player for 16-bit mono PCM from a realtime model."""

    def voices(self) -> list[str]:
        """The language codes ("es-AR", "en-US") of the installed voices."""
