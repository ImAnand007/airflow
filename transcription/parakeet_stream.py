from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from . import langid
from .base import SR, Update

if TYPE_CHECKING:
    from .bias import HotList
    from .parakeet import ParakeetRedecode


@dataclass
class _EmptyDecode:
    text: str = ""
    sentences: list = field(default_factory=list)

    @property
    def tokens(self) -> list:
        """No tokens are heard in digital silence."""
        return []


def _confidence(score: object) -> float:
    if isinstance(score, (float, int)) and not isinstance(score, bool) and 0 <= score <= 1:
        return float(score)
    return 0.0


class _Stream:
    """Re-decode the audio heard so far on every hop."""
    def __init__(self, b: ParakeetRedecode):
        if b.max_samples <= 0:
            raise ValueError("max_samples must be positive")

        self.b = b
        self.audio = np.zeros(0, dtype=np.float32)
        self.start = 0                 # absolute sample index of audio[0]
        self.total = 0                 # absolute samples received, == start + len(audio)
        self._final_only = False
        self.decoded_at = 0            # absolute samples covered by the last decode
        self.seq = 0
        self.committed: list[list] = []      # timed words (see _timed_words) for audio that left the buffer
        self.pending: list[list] = []        # timed words of the last decode
        self.last = Update(0.0, "", lang=b.lang if b.lang != "auto" else "")

    def defer_until_finish(self, maximum_samples: int) -> None:
        """Skip partial results when the entire bounded utterance fits the model window."""
        self._final_only = 0 < maximum_samples <= self.b.max_samples

    def feed(self, chunk: np.ndarray, *, partial: bool = True) -> list[Update]:
        chunk = np.asarray(chunk, dtype=np.float32).reshape(-1)
        updates: list[Update] = []
        offset = 0
        while offset < len(chunk):
            piece_size = min(len(chunk) - offset, self.b.max_samples)
            overflow = max(0, len(self.audio) + piece_size - self.b.max_samples)
            should_decode_before_trim = overflow > 0 and self.start + overflow > self.decoded_at
            if should_decode_before_trim:
                updates.append(self._decode())

            if overflow > 0:
                self._commit(overflow)
                self.audio = self.audio[overflow:]
                self.start += overflow

            self.audio = np.concatenate([self.audio, chunk[offset:offset + piece_size]])
            self.total += piece_size
            offset += piece_size

            due = self.total - self.decoded_at >= self.b.hop and len(self.audio) >= SR // 4
            if partial and not self._final_only and due:
                updates.append(self._decode())

        return updates

    def finish(self) -> Update:
        if self.total > self.decoded_at and self.total >= SR // 10:
            self._decode()
        return self.last

    def _commit(self, cut: int) -> None:
        """Move the words decoded for the audio about to leave the buffer into the prefix."""
        boundary = self.start + cut
        keep = []
        for word in self.pending:
            if word[3] <= boundary:
                self.committed.append(word)
            else:
                keep.append(word)
        self.pending = keep

    def _decode(self) -> Update:
        t0 = time.perf_counter()
        r = self._decode_audio()
        self.decoded_at = self.total
        self.pending = [p for p in self._timed_words(r) if p[0]]
        timed = self.committed + self.pending
        words = [[w[0], w[1]] for w in timed]
        word_times = [(round(w[2] / SR, 3), round(w[3] / SR, 3)) for w in timed]
        text = r.text.strip()
        if self.committed:
            prefix = " ".join(w[0] for w in self.committed)
            text = f"{prefix} {text}".strip()
        lang = self.b.lang if self.b.lang != "auto" else langid.detect(text, self.b.languages, default=self.last.lang or getattr(self.b, "default_language", ""))
        self.seq += 1
        self.last = Update(round(self.total / SR, 3), text, words, [], lang,
                           round((time.perf_counter() - t0) * 1e3, 1), seq=self.seq, word_times=word_times,
                           word_times_exact=bool(timed) and all(w[4] for w in timed))
        if not self.committed:
            confidences = (getattr(token, "confidence", None) for sentence in r.sentences for token in sentence.tokens)
            self.last.token_floor = min((_confidence(score) for score in confidences), default=0.0)
        return self.last

    def _timed_words(self, decoded) -> list[list]:
        """[word, confidence, start sample, end sample, timed] for each word, samples from stream start."""
        words: list = []
        last_end_missing = False
        for token in (token for sentence in decoded.sentences for token in sentence.tokens):
            raw = getattr(token, "confidence", None)   # a real 0.0 is certain, not missing
            confidence = 1.0 if raw is None else float(raw)
            start = getattr(token, "start", None)
            end = getattr(token, "end", None)
            end_sample = self.total if end is None else self._sample(end)
            exact = start is not None and end is not None
            starts_word = token.text.startswith(" ") or not words
            if starts_word and last_end_missing and start is not None:
                words[-1][3] = max(words[-1][2], self._sample(start))
            last_end_missing = end is None
            if starts_word:
                previous_end = words[-1][3] if words else self.start
                start_sample = previous_end if start is None else self._sample(start)
                words.append([token.text.strip(), confidence, start_sample, max(start_sample, end_sample), exact])
                continue

            words[-1][0] += token.text
            words[-1][1] *= confidence
            words[-1][3] = max(words[-1][2], end_sample)
            words[-1][4] = words[-1][4] and exact

        return words

    def _sample(self, seconds: float | None) -> int:
        """The absolute sample of a time the decoder gives in seconds of the current buffer."""
        return int(round(self.start + (0.0 if seconds is None else seconds) * SR))

    def _decode_audio(self):
        return self.b.decode(self.audio)


class _ScreenStream(_Stream):
    def __init__(self, b: ParakeetRedecode, should_suppress_stationary_noise: bool = False):
        super().__init__(b)
        self._preview: tuple[int, object] | None = None
        self.screen: HotList | None = None
        self.should_suppress_stationary_noise = should_suppress_stationary_noise

    def prefer(self, words: list[str]) -> None:
        """Favour these words (the labels of the window in front) for the rest of this utterance."""
        self._preview = None
        self.screen = self.b.prepare_screen_words(words)

    def prepare_silent_end(self, samples: int) -> None:
        """Decode one predicted silent block without committing any transcript."""
        if not self._final_only or self.start or self.should_suppress_stationary_noise:
            return
        if samples <= 0 or self.total + samples > self.b.max_samples:
            return

        padded = np.pad(self.audio, (0, samples))
        self._preview = self.total + samples, self.b.decode(padded, self.screen)

    def feed_captured(self, chunk: np.ndarray, age_in_seconds: float) -> list[Update] | None:
        """Skip stale previews when a newer decode is already due, preserving the rolling prefix."""
        if age_in_seconds < self.b.hop / SR:
            return self.feed(chunk)

        self.feed(chunk, partial=False)
        return None

    def feed(self, chunk: np.ndarray, *, partial: bool = True) -> list[Update]:
        try:
            if self._preview and (self.total + np.size(chunk) != self._preview[0] or np.any(chunk)):
                self._preview = None

            return super().feed(chunk, partial=partial)
        except Exception:
            self.screen = None
            raise

    def finish(self) -> Update:
        try:
            return super().finish()
        finally:
            self._preview = None
            self.screen = None

    def _decode_audio(self):
        if self._preview and self._preview[0] == self.total:
            return self._preview[1]

        if self._is_stationary_noise():
            return _EmptyDecode()

        return self.b.decode(self.audio, self.screen)

    def retry_stop(self, words: tuple[str, ...]) -> str:
        """Allow one retry only on a completed, bounded stop recording."""
        if not self._final_only or self.start or not self.total or self.total != self.decoded_at:
            return ""

        self._final_only = False
        retry = getattr(self.b, "retry_stop", None)
        return retry(self.audio, words) if callable(retry) else ""

    def _is_stationary_noise(self) -> bool:
        if not self.should_suppress_stationary_noise:
            return False

        from .stationary import is_stationary_noise

        return is_stationary_noise(self.audio)
