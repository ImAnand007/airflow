from __future__ import annotations

import re
import sys
from collections import deque
from functools import lru_cache
from typing import Protocol

import numpy as np

from . import negation
from .audio import CHUNK, SR, Endpointer
from .audio_stop import StopMark, capture_stop, may_replay
from .lang import all_packs, fold
from .phase import LongPhase
from .safety import StopFlag
from .wake import Wake

# A stop is a few words said at a running task: a stop phrase and nothing else, fillers aside.
# A sentence that merely contains one ("para" is also Spanish for "for") is not a stop.
LONGEST_STOP_IN_WORDS = 6
# A stop phrase is said in well under this. Speech that goes on longer is not decoded any further.
LONGEST_STOP_IN_SECONDS = 4.0
MAXIMUM_STOP_SAMPLES = int(LONGEST_STOP_IN_SECONDS * SR)
# The chunks just before speech was detected, the first sounds of what is said (as in `listen`).
PRE_ROLL_CHUNKS = 4

_WORDS = re.compile(r"\w+")


class SpeechStream(Protocol):
    def feed(self, chunk: np.ndarray) -> list: ...

    def finish(self) -> object: ...


class SpeechBackend(Protocol):
    def stream(self) -> SpeechStream: ...


_Phrases = frozenset[tuple[str, ...]]


@lru_cache(maxsize=1)
def _stop_phrases() -> tuple[_Phrases, _Phrases]:
    packs = all_packs()
    phrases = {tuple(_WORDS.findall(fold(phrase))) for pack in packs for phrase in pack.stop_phrases}
    fillers = {tuple(_WORDS.findall(fold(str(word))))
               for pack in packs for word in (pack.fast or {}).get("fillers") or []}
    return frozenset(phrases - {()}), frozenset(fillers - {()})


@lru_cache(maxsize=1)
def _stop_names() -> _Phrases:
    names = {tuple(_WORDS.findall(fold(name))) for pack in all_packs() for name in pack.stop_names}
    return frozenset(names - {()})


@lru_cache(maxsize=1)
def _stop_words() -> tuple[str, ...]:
    return tuple(sorted({word for pack in all_packs() for phrase in pack.stop_phrases for word in phrase.split()}))


@lru_cache(maxsize=1)
def _wake() -> Wake:
    return Wake()


def _can_retry(text: str) -> bool:
    words = _WORDS.findall(fold(text))
    if len(words) != 2:
        return len(words) == 1

    phrases, _ = _stop_phrases()
    if any((word,) in phrases for word in words):
        return False

    return any(len(phrase) == 2 and (words[0] == phrase[0] or words[1] == phrase[1]) for phrase in phrases)


def _filler_width(words: tuple[str, ...], fillers: _Phrases, leading: bool) -> int:
    for width in range(len(words), 0, -1):
        candidate = words[:width] if leading else words[-width:]
        if candidate in fillers:
            return width

    return 0


def _only_stop_commands(words: tuple[str, ...], phrases: _Phrases) -> bool:
    if words in phrases:
        return True

    boundaries = [0]
    for end in range(1, len(words) + 1):
        if any(words[start:end] in phrases for start in boundaries):
            boundaries.append(end)

    return bool(words) and boundaries[-1] == len(words)


def is_stop_phrase(text: str) -> bool:
    """Recognize a short stop command, with only a wake phrase or the name before it and fillers around it."""
    said = text or ""
    words = tuple(_WORDS.findall(fold(_wake().strip(said, "") or said)))
    if not words or len(words) > LONGEST_STOP_IN_WORDS:
        return False

    phrases, fillers = _stop_phrases()
    openings = fillers | _stop_names()
    while words not in phrases and (width := _filler_width(words, openings, leading=True)):
        words = words[width:]
    while words not in phrases and (width := _filler_width(words, fillers, leading=False)):
        words = words[:-width]

    return _only_stop_commands(words, phrases)


def is_named_stop(text: str) -> bool:
    """Recognize a short stop command that opens with the product name."""
    words = tuple(_WORDS.findall(fold(text or "")))
    return bool(_filler_width(words, _stop_names(), leading=True)) and is_stop_phrase(text)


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
        self._mark: StopMark | None = None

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

            mark = capture_stop(self._stop)
            if generation != self._generation or mark != self._mark:
                self._forget()
                self._generation = generation
                self._mark = mark

            if mark.is_set:
                self._forget()
                return True

            self._hear_or_stop(chunk, is_key_open)
            return True

    def _hear_or_stop(self, chunk: np.ndarray, is_key_open: bool | None) -> None:
        try:
            self._listen(chunk, is_key_open)
        except Exception as error:
            self._stop_current()
            self._forget()
            print(f"stop listener failed ({type(error).__name__})", file=sys.stderr)

    def _forget(self) -> None:
        """Drop an utterance begun in a long phase that ended: it is never decoded out of one."""
        self._is_hearing, self._stream, self._samples = False, None, 0
        self._endpointer.reset()
        self._pre.clear()

    def _listen(self, chunk: np.ndarray, is_key_open: bool | None) -> None:
        if is_key_open is False:
            if self._is_hearing:
                self._end()

            self._forget()
            return

        event = self._endpointer.feed(chunk)
        if is_key_open:
            event = "start" if self._endpointer.in_speech and not self._is_hearing else None
        if not self._is_hearing and event != "start":
            self._pre.append(chunk)
            return

        if not self._is_hearing:
            self._begin()

        self._take(chunk)

        if event == "end":
            self._end()
        elif is_key_open is None and self._endpointer.quiet == self._endpointer.silence_chunks - 1:
            self._prepare_silent_end(chunk)

    def _prepare_silent_end(self, chunk: np.ndarray) -> None:
        if len(chunk) != CHUNK or self._samples + CHUNK > MAXIMUM_STOP_SAMPLES or np.any(chunk):
            return

        prepare = getattr(self._stream, "prepare_silent_end", None)
        if callable(prepare):
            prepare(CHUNK)

    def _begin(self) -> None:
        self._is_hearing, self._stream, self._samples = True, self._backend.stream(), 0
        defer = getattr(self._stream, "defer_until_finish", None)
        if callable(defer):
            defer(MAXIMUM_STOP_SAMPLES)

        for chunk in self._pre:
            self._take(chunk)
        self._pre.clear()

    def _take(self, chunk: np.ndarray) -> None:
        if self._stream is None:
            return

        self._samples += len(chunk)
        if self._samples > MAXIMUM_STOP_SAMPLES:
            self._stream = None
            return

        self._stream.feed(chunk)

    def _end(self) -> None:
        stream, self._stream, self._is_hearing = self._stream, None, False
        if stream is None:
            return

        heard = stream.finish()
        text = getattr(heard, "text", "") or ""
        if is_stop_phrase(text) or self._retry(stream, text, getattr(heard, "lang", "")):
            self._stop_current()

    def _retry(self, stream: SpeechStream, text: str, language: str) -> bool:
        retry = getattr(stream, "retry_stop", None)
        if not callable(retry) or not _can_retry(text):
            return False

        if negation.guard(text, language).holds or not may_replay(self._stop, self._mark, None):
            return False

        return is_stop_phrase(retry(_stop_words()))

    def _stop_current(self) -> None:
        mark = self._mark
        if mark is None or not may_replay(self._stop, mark, None):
            return

        conditional = getattr(self._stop, "set_if_current", None)
        if callable(conditional):
            conditional(mark.revision)
        else:
            self._stop.set()
