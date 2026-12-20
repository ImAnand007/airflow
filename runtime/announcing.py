from __future__ import annotations

import os
import threading
import time
import weakref
from collections.abc import Callable

from . import speak
from .realtime.schema import AudioOut
from .stopflag import StopFlag

WATCH_INTERVAL_SECONDS = 0.25


def _pause_until_next_tick(interval_in_seconds: float) -> bool:
    time.sleep(interval_in_seconds)
    return False


def settings_revision() -> object:
    """A token that changes whenever the saved settings file is written, or None while it is absent."""
    from . import activation

    try:
        info = os.stat(activation.settings_path())
    except OSError:
        return None
    return (info.st_ino, info.st_mtime_ns)


def build() -> speak.Announcer:
    """The announcer for short spoken replies, from this Mac's host and the speech policy."""
    from . import host, preferences

    choice = speak.SpeechChoice(is_enabled=preferences.speak_replies, settings_revision=settings_revision)
    announcer = speak.Announcer(host.current().voice.speaker(), speak.settings(), choice)
    start_watch(announcer)
    return announcer


def _hush_once(announcer_of: Callable[[], speak.Announcer | None]) -> bool:
    announcer = announcer_of()
    if announcer is None:
        return False

    announcer.hush_if_disabled()
    return True


def watch_disabled(announcer_of: Callable[[], speak.Announcer | None],
                   interval_in_seconds: float = WATCH_INTERVAL_SECONDS,
                   wait: Callable[[float], bool] = _pause_until_next_tick) -> None:
    """Hush a reply in progress as soon as speaking is turned off or the saved settings change.

    The saved choice lives in preferences and nothing else signals its change, so a short poll is
    the only way to react while a reply is being spoken and no other event arrives. The announcer
    is looked up on every tick and never kept, so the poll ends on its own once the caller drops it.
    """
    while not wait(interval_in_seconds):
        if not _hush_once(announcer_of):
            return


def start_watch(announcer: speak.Announcer,
                interval_in_seconds: float = WATCH_INTERVAL_SECONDS,
                wait: Callable[[float], bool] = _pause_until_next_tick) -> None:
    """Start the one background poll that silences a reply when speaking is turned off.

    The announcer is held weakly, so service shutdown and a failed build end the poll instead of
    leaving a thread waking every tick for the life of the process.
    """
    start = weakref.ref(announcer)
    threading.Thread(target=watch_disabled, args=(start, interval_in_seconds, wait),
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
        """Stop a reply in progress when speaking has been turned off or the saved settings changed."""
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
