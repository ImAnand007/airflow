from __future__ import annotations

from collections.abc import Callable

from ..stopflag import StopFlag
from .schema import AudioOut, RealtimeBackend


def is_stop_phrase(text: str) -> bool:
    """Whether a heard transcript is a stop phrase of the language packs."""
    from ..hush import is_stop_phrase as heard

    return heard(text)


class BargeIn:
    def __init__(self, backend: RealtimeBackend, audio_out: AudioOut, stop_flag: StopFlag,
                 answer_pending: Callable[[str], None], interrupted: str) -> None:
        self._backend = backend
        self._audio_out = audio_out
        self._stop_flag = stop_flag
        self._answer_pending = answer_pending
        self._interrupted = interrupted

    def speech_started(self) -> None:
        """The user began talking over the reply: stop everything at once."""
        self._interrupt()

    def heard(self, text: str) -> None:
        """A transcript arrived: stop everything at once when it is a stop phrase."""
        if is_stop_phrase(text):
            self._interrupt()

    def _interrupt(self) -> None:
        self._backend.cancel_response()
        self._audio_out.stop()
        self._stop_flag.set()
        self._answer_pending(self._interrupted)
