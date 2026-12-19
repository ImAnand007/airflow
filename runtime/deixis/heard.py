from __future__ import annotations

from typing import TYPE_CHECKING

from .. import lang as L
from ..fast import _TOKEN
from .schema import Heard, TimedWord

if TYPE_CHECKING:
    from transcription.base import Update

MILLISECONDS_PER_SECOND = 1000.0


def tokens_of(text: str) -> tuple[str, ...]:
    """The folded tokens of a text, cut the way the rules cut a sentence (runtime/fast.py)."""
    return tuple(L.fold(token) for token in _TOKEN.findall(text))


def estimated_times(words: list[str], duration_in_seconds: float) -> list[tuple[float, float]]:
    """Each word's span when the speech model gave none: the audio heard so far shared out by the
    length of the words, so a word ends as far into the audio as its last letter is into the text."""
    letters = [max(1, len(word.strip())) for word in words]
    total = sum(letters)
    spans, passed = [], 0
    for count in letters:
        start = duration_in_seconds * passed / total
        passed += count
        spans.append((start, duration_in_seconds * passed / total))

    return spans


def heard_from(update: Update, now_in_seconds: float, origin_in_seconds: float | None = None) -> Heard:
    """Place the words of one decode on the pointer's clock.

    With `origin_in_seconds`, when the first audio of the stream was captured, each word is that
    far into it: however long the audio waited before it was heard. Without it (a source that
    does not stamp its audio), the decode is taken to have run on the audio that had arrived when
    it started: `now` less what the decode took is when the audio up to `update.time` had been
    heard, and every word is that far before it. The times are exact when the speech model timed
    every word itself; otherwise they are estimated from the length of the words over the audio,
    and marked as estimated.
    """
    words = [str(word) for word, *_ in update.words]
    times = list(update.word_times or [])
    is_timed = len(times) == len(words)
    if not is_timed:
        times = estimated_times(words, float(update.time))

    offset = origin_in_seconds if origin_in_seconds is not None else _decode_start_offset(update, now_in_seconds)
    timed = tuple(TimedWord(tokens_of(word), start + offset, end + offset) for word, (start, end) in zip(words, times))
    return Heard(timed, is_exact=is_timed and bool(update.word_times_exact))


def _decode_start_offset(update: Update, now_in_seconds: float) -> float:
    """Where the stream's audio starts on the pointer's clock, taking the audio up to `update.time`
    as heard just before the decode started."""
    heard_at = now_in_seconds - float(update.compute_ms or 0.0) / MILLISECONDS_PER_SECOND
    return heard_at - float(update.time)
