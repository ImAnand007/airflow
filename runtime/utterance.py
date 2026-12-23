from __future__ import annotations

import functools
import threading
import time
from concurrent.futures import Future
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import screenwords
from .hush import StopListener
from .partial_confidence import partial_confidence

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractContextManager

    import numpy as np
    from transcription.base import Update

    from .command_owner import VoiceLease
    from .holdbuffer import HoldBuffer
    from .hush import SpeechBackend, SpeechStream
    from .live import LiveCommand, LiveReport
    from .snapshot import Snapshot


def feed_command(stream: SpeechStream, chunk: np.ndarray, captured_at: float | None) -> list[Update] | None:
    """Feed every sample, allowing a held command to skip obsolete partial results."""
    timed_feed = getattr(stream, "feed_captured", None)
    if captured_at is None or not callable(timed_feed):
        return stream.feed(chunk)

    return timed_feed(chunk, time.monotonic() - captured_at)


def finish_stream(stream: SpeechStream, decoding: AbstractContextManager, error: str) -> tuple[object | None, str]:
    """Preserve the first decode error while still letting the utterance close."""
    try:
        with decoding:
            return stream.finish(), error
    except Exception as failure:
        return None, error or f"{type(failure).__name__}: {failure}"


def level_meter(factory):
    """The meter's floor and ceiling from data/stt.yaml, or the measured defaults."""
    try:
        from transcription import config
        section = config().get("level") or {}
        return factory(float(section.get("floor", 0.004)), float(section.get("ceiling", 0.2)))
    except (OSError, TypeError, ValueError):
        return factory()


def prefer_screen_words(stream, snapshot: Snapshot | None, limits: screenwords.ScreenWordLimits) -> None:
    """Hand the labels of the window in front to the speech model, for this utterance only.
    Backends that cannot favour words have no `prefer`."""
    prefer = getattr(stream, "prefer", None)
    if prefer is None or snapshot is None:
        return

    prefer(screenwords.screen_words(snapshot, limits))


@dataclass(frozen=True)
class HeardSoFar:
    update: Update
    text: str
    lang: str
    quiet_ms: float
    is_fresh: bool


@dataclass(frozen=True)
class PartialFollower:
    live: LiveCommand
    voice: VoiceLease
    on_partial: Callable[[Update], None] | None
    may_close: bool

    def is_over(self, heard: HeardSoFar) -> bool:
        """Act on what is heard of a sentence so far, and tell whether it is over with no silence after it."""
        if heard.is_fresh:
            self.voice.hear(heard.update)
            if self.on_partial:
                self.on_partial(heard.update)

        self.live.update(heard.text, heard.lang, heard.quiet_ms, partial_confidence(heard.update), heard.is_fresh)

        return self.may_close and self.live.should_close(heard.text, heard.lang, heard.quiet_ms)


def _finish_into(finished: Future[LiveReport], finish: Callable[[], LiveReport]) -> None:
    try:
        finished.set_result(finish())
    except BaseException as error:  # noqa: BLE001  raised again on the listening thread, as if finish had run there
        finished.set_exception(error)


class RunningCommand:
    def __init__(self, live: LiveCommand, held: HoldBuffer, backend: SpeechBackend) -> None:
        """Bind the command, its audio buffer and the speech backend."""
        self._live = live
        self._held = held
        self._backend = backend

    def finish(self, command: str, lang: str, t_end: float | None) -> LiveReport:
        """Finish a command on a thread of its own while the listening thread reads the audio.

        Args:
            command: Command text accepted for the agent.
            lang: Language code of the command.
            t_end: When the speech ended.

        Returns:
            The report from `live.finish`, or the exception it raised.
        """
        stop_flag = self._live.ex.stop
        self._held.observe_stop(stop_flag)
        finished: Future[LiveReport] = Future()
        threading.Thread(target=_finish_into,
                         args=(finished, functools.partial(self._live.finish, command, lang, t_end)),
                         name="command", daemon=True).start()
        stop_listener = StopListener(self._backend, self._live.long_running, stop_flag)
        try:
            while not finished.done():
                if not self._held.read_during_command(stop_listener, stop_flag):
                    break
            return finished.result()
        finally:
            self._held.observe_stop(stop_flag)
