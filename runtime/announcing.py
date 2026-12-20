from __future__ import annotations

import threading
import time
from collections.abc import Callable

from . import speak
from .realtime.schema import AudioOut
from .stopflag import StopFlag

WATCH_INTERVAL_SECONDS = 0.25


def _pause_until_next_tick(interval_in_seconds: float) -> bool:
    time.sleep(interval_in_seconds)
    return False


def build() -> speak.Announcer:
    """The announcer for short spoken replies, from this Mac's host and the speech policy."""
    from . import host, preferences

    choice = speak.SpeechChoice(is_enabled=preferences.speak_replies)
    announcer = speak.Announcer(host.current().voice.speaker(), speak.settings(), choice)
    start_watch(announcer.hush_if_disabled)
    return announcer


def watch_disabled(hush_if_disabled: Callable[[], None],
                   interval_in_seconds: float = WATCH_INTERVAL_SECONDS,
                   wait: Callable[[float], bool] = _pause_until_next_tick) -> None:
    """Hush a reply in progress as soon as the person turns speaking off.

    The saved choice lives in preferences and nothing else signals its change, so a short poll is
    the only way to react while a reply is still being spoken and no other event arrives.
    """
    while not wait(interval_in_seconds):
        hush_if_disabled()


def start_watch(hush_if_disabled: Callable[[], None]) -> None:
    """Start the one background poll that silences a reply when the person turns speaking off."""
    threading.Thread(target=watch_disabled, args=(hush_if_disabled,),
                     name="freefall-speech-watch", daemon=True).start()


class Replies:
    def __init__(self, announcer: speak.Announcer | None = None, stop: StopFlag | None = None) -> None:
        self._announcer = announcer
        self._stop = stop

    def notified(self, kind: str, data: dict) -> None:
        """Act on one event the session reports: speak an answer, or hush for a new utterance.

        The person's saved choice is checked on every event, so turning speaking off silences a
        reply that is being spoken without waiting for the next command.
        """
        self.hush_if_disabled()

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

    def hush_if_disabled(self) -> None:
        """Stop a reply in progress when the person has turned speaking off."""
        if self._announcer is not None:
            self._announcer.hush_if_disabled()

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
