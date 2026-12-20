from __future__ import annotations

from . import speak
from .realtime.schema import AudioOut
from .stopflag import StopFlag


def build() -> speak.Announcer:
    """The announcer for short spoken replies, from this Mac's host and the saved choice."""
    from . import host

    return speak.Announcer(host.current().voice.speaker(), speak.settings())


class Replies:
    def __init__(self, announcer: speak.Announcer | None = None, stop: StopFlag | None = None) -> None:
        self._announcer = announcer
        self._stop = stop

    def notified(self, kind: str, data: dict) -> None:
        """Act on one event the session reports: speak an answer, or hush for a new utterance."""
        if kind == "answer":
            self.answer(data.get("text", ""), data.get("lang", ""))
        elif kind == "state" and data.get("value") == "listening":
            self.hush()

    def answer(self, text: str, lang: str) -> bool:
        """Speak one answer, unless the command has been stopped; True when something was spoken."""
        if self._announcer is None:
            return False
        if self.stopped():
            return False
        return self._announcer.answer(text, lang)

    def hush(self) -> None:
        """Stop speaking at once, dropping whatever was queued."""
        if self._announcer is not None:
            self._announcer.hush()

    def stopped(self) -> bool:
        """Whether the command has been stopped; hushes when it has."""
        if self._stop is None or not self._stop.is_set():
            return False
        self.hush()
        return True


def hush_at_stop(replies: Replies | None = None, audio_out: AudioOut | None = None) -> None:
    """Silence speech the moment the stop key is pressed, before the next event is handled.

    Args:
        replies: The spoken-reply wrapper, None before the command loop is built.
        audio_out: The live conversation's player, None when no conversation is running.
    """
    if replies is not None:
        replies.hush()
    if audio_out is not None:
        audio_out.stop()
