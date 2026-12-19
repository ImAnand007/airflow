from __future__ import annotations

import re
from collections import deque
from functools import lru_cache
from typing import Protocol

import numpy as np

from .audio import SR, Endpointer
from .lang import all_packs, fold
from .phase import LongPhase
from .safety import StopFlag

# A stop is a few words said at a running task: a stop phrase and nothing else, fillers aside.
# A sentence that merely contains one ("para" is also Spanish for "for") is not a stop.
LONGEST_STOP_IN_WORDS = 6
# A stop phrase is said in well under this. Speech that goes on longer is not decoded any further.
LONGEST_STOP_IN_SECONDS = 4.0
# The chunks just before speech was detected, the first sounds of what is said (as in `listen`).
PRE_ROLL_CHUNKS = 4

_WORDS = re.compile(r"\w+")


class SpeechStream(Protocol):
    def feed(self, chunk: np.ndarray) -> list: ...

    def finish(self) -> object: ...


class SpeechBackend(Protocol):
    def stream(self) -> SpeechStream: ...


@lru_cache(maxsize=1)
def _stop_phrases() -> tuple[tuple[tuple[str, ...], ...], tuple[tuple[str, ...], ...]]:
    """Every pack's stop phrases and fillers as folded words, the longest fillers first."""
    packs = all_packs()
    phrases = {tuple(_WORDS.findall(fold(phrase))) for pack in packs for phrase in pack.stop_phrases}
    fillers = {tuple(_WORDS.findall(fold(str(word))))
               for pack in packs for word in (pack.fast or {}).get("fillers") or []}
    return (tuple(phrase for phrase in phrases if phrase),
            tuple(sorted((filler for filler in fillers if filler), key=len, reverse=True)))


def _past_leading_fillers(words: list[str], start: int, fillers: tuple[tuple[str, ...], ...]) -> int:
    """Where the words start once the fillers at the front are left out."""
    position = start
    while position < len(words):
        width = next((len(filler) for filler in fillers
                      if tuple(words[position:position + len(filler)]) == filler), 0)
        if width == 0:
            break
        position += width
    return position


def _before_trailing_fillers(words: list[str], start: int, fillers: tuple[tuple[str, ...], ...]) -> int:
    """Where the words end once the fillers at the back are left out."""
    end = len(words)
    while end > start:
        width = next((len(filler) for filler in fillers
                      if tuple(words[end - len(filler):end]) == filler), 0)
        if width == 0:
            break
        end -= width
    return end


def _only_the_phrase(words: list[str], phrase: tuple[str, ...], fillers: tuple[tuple[str, ...], ...]) -> bool:
    """Whether the phrase is all that was said, filler phrases at either end aside."""
    start = _past_leading_fillers(words, 0, fillers)
    end = _before_trailing_fillers(words, start, fillers)
    return tuple(words[start:end]) == phrase


def is_stop_phrase(text: str) -> bool:
    """Whether a decode is a stop: a stop phrase and nothing else, fillers aside (data/lang: stop_phrases)."""
    words = _WORDS.findall(fold(text or ""))
    if not words or len(words) > LONGEST_STOP_IN_WORDS:
        return False

    phrases, fillers = _stop_phrases()

    return any(_only_the_phrase(words, phrase, fillers) for phrase in phrases)


class StopListener:
    """Hears the audio read while a command runs, during its long phases only, for a stop phrase."""

    def __init__(self, backend: SpeechBackend, phase: LongPhase, stop: StopFlag) -> None:
        self._backend, self._phase, self._stop = backend, phase, stop
        self._endpointer = Endpointer()           # its own: where the stop starts and ends, not the command's
        self._pre: deque = deque(maxlen=PRE_ROLL_CHUNKS)
        self._is_hearing = False                  # an utterance is open
        self._stream: SpeechStream | None = None  # its speech stream; None once it is too long to be a stop
        self._samples = 0
        self._generation: int | None = None

    def hear(self, chunk: np.ndarray, is_key_open: bool | None) -> bool:
        """Listen to one chunk read while a command runs.

        Args:
            chunk: The samples, unstamped.
            is_key_open: In hold mode, whether the key to talk was down when the chunk was read;
                None when every sound counts (always or wake mode, no wake phrase needed).

        Returns:
            True when a long phase took the chunk (heard for a stop, then dropped); False when the
            phase is not long and the chunk is left to the normal path, untouched.
        """
        with self._phase.hearing_generation() as generation:
            if generation is None:
                self._forget()
                self._generation = None
                return False

            if generation != self._generation:
                self._forget()
                self._generation = generation

            if self._stop.is_set():
                self._forget()
                return True

            self._listen(chunk, is_key_open)
            return True

    def _forget(self) -> None:
        """Drop an utterance begun in a long phase that ended: it is never decoded out of one."""
        self._is_hearing, self._stream, self._samples = False, None, 0
        self._endpointer.reset()
        self._pre.clear()

    def _listen(self, chunk: np.ndarray, is_key_open: bool | None) -> None:
        event = self._event(self._endpointer.feed(chunk), is_key_open)
        if not self._is_hearing and event != "start":
            self._pre.append(chunk)
            return

        if not self._is_hearing:
            self._begin()

        if is_key_open is not False:
            self._take(chunk)

        if event == "end":
            self._end()

    def _event(self, event: str | None, is_key_open: bool | None) -> str | None:
        """Where an utterance starts and ends. In hold mode the key decides, as in `listen`: speech
        with the key down starts one, letting the key go ends it."""
        if is_key_open is None:
            return None if self._is_hearing and event == "start" else event

        if not self._is_hearing:
            in_speech = event == "start" or getattr(self._endpointer, "in_speech", False)
            return "start" if is_key_open and in_speech else None

        return None if is_key_open else "end"

    def _begin(self) -> None:
        self._is_hearing, self._stream, self._samples = True, self._backend.stream(), 0
        for chunk in self._pre:
            self._take(chunk)
        self._pre.clear()

    def _take(self, chunk: np.ndarray) -> None:
        if self._stream is None:
            return

        self._samples += len(chunk)
        if self._samples > LONGEST_STOP_IN_SECONDS * SR:
            self._stream = None
            return

        try:
            self._stream.feed(chunk)
        except Exception:  # noqa: BLE001  a broken decode only means this utterance is not heard as a stop
            self._stream = None

    def _end(self) -> None:
        stream, self._stream, self._is_hearing = self._stream, None, False
        if stream is None:
            return

        try:
            heard = stream.finish()
        except Exception:  # noqa: BLE001  a broken decode only means this utterance is not heard as a stop
            return

        if is_stop_phrase(getattr(heard, "text", "") or ""):
            self._stop.set()
