"""Streaming logic of the Parakeet re-decode backend, checked with a fake model.

No real model, audio, GPU or microphone is touched (AGENTS.md rules 1 and 2): `_Stream` is
given a backend object whose `decode` is deterministic, so these tests exercise the rolling
buffer, the committed prefix, token confidence and the decode sequence on their own.

The fake names every decoded word by the absolute block it covers. `ramp` writes each sample
as its own index, so the fake can recover where the buffer began and keep the same word names
across re-decodes: a word lost when the buffer is cut shows up as a missing name.
"""
from __future__ import annotations

import numpy as np

from transcription.base import SR, Update
from transcription.parakeet import _ScreenStream, _Stream

BLOCK = 4000          # samples per decoded word (0.25 s)
MAX_SAMPLES = 16000   # rolling-buffer limit (1 s), well above SR // 4
HOP = 800             # 50 ms


class Token:
    def __init__(self, text: str, start: float, end: float, confidence: float | None = 1.0):
        self.text, self.start, self.end, self.confidence = text, start, end, confidence


class Sentence:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens


class Result:
    def __init__(self, text: str, sentences: list[Sentence]):
        self.text, self.sentences = text, sentences


class FakeBackend:
    """A decoder keyed on absolute position.

    Each sample carries its own absolute index as its value, so `decode` recovers where the
    buffer began (`base`) and names each `BLOCK`-sample word `w<absolute block>`.
    """

    def __init__(self, block: int = BLOCK, max_samples: int = MAX_SAMPLES, hop: int = HOP,
                 lang: str = "es", confidences: dict[int, float | None] | None = None):
        self.block, self.max_samples, self.hop = block, max_samples, hop
        self.lang, self.languages = lang, ["es", "en"]
        self.calls = 0
        self.confidences = confidences or {}

    def decode(self, audio: np.ndarray) -> Result:
        self.calls += 1
        if len(audio) == 0:
            return Result("", [])
        base = int(round(float(audio[0]) * SR))
        tokens = []
        for b in range(len(audio) // self.block):
            lo = b * self.block
            hi = min((b + 1) * self.block, len(audio))
            idx = (base + lo) // self.block
            tokens.append(Token(f" w{idx}", lo / SR, hi / SR, self.confidences.get(idx, 1.0)))
        text = "".join(t.text for t in tokens).strip()
        return Result(text, [Sentence(tokens)] if tokens else [])


def ramp(start: int, n: int) -> np.ndarray:
    """`n` samples whose value is their own absolute index divided by SR."""
    return (np.arange(start, start + n, dtype=np.float64) / SR).astype(np.float32)


def run(s: _Stream, feeds: int = 1, size: int = BLOCK * 2, total: int = 0):
    """Feed `feeds` chunks of `size` samples; return (updates, new total)."""
    updates: list[Update] = []
    for _ in range(feeds):
        updates += s.feed(ramp(total, size))
        total += size
    return updates, total


# ------------------------------------------------------------------ defect 1: the frozen buffer
def test_updates_keep_coming_after_the_buffer_is_full():
    """Once the rolling buffer caps, absolute samples must still drive new decodes."""
    s = _Stream(FakeBackend())
    updates, total = run(s, feeds=8, size=BLOCK * 2)      # 4 s into a 1 s buffer
    assert len(updates) == 8, [u.time for u in updates]   # a decode per 0.5 s feed
    assert updates[-1].time == round(total / SR, 3) == 4.0
    assert [u.seq for u in updates] == [1, 2, 3, 4, 5, 6, 7, 8]


def test_text_that_left_the_buffer_is_kept_as_a_committed_prefix():
    """A cut buffer must not drop the words already decoded for the lost audio."""
    s = _Stream(FakeBackend())
    _, total = run(s, feeds=6, size=BLOCK * 2)            # 3 s into a 1 s buffer
    u = s.finish()
    words = [w for w, _ in u.words]
    assert words[0] == "w0", words                         # audio long gone from the buffer
    assert words[-1] == "w11", words                       # total 48000 / 4000 - 1
    assert words == [f"w{i}" for i in range(12)], words    # kept once, in order, no gap


def test_finish_returns_the_last_audio_after_the_buffer_is_full():
    """`finish` must decode audio heard past the buffer cap, not replay the old text."""
    s = _Stream(FakeBackend())
    _, total = run(s, feeds=6, size=BLOCK * 2)
    s.feed(ramp(total, BLOCK))                             # 0.25 s more, no hop yet
    u = s.finish()
    assert "w12" in u.text


def test_feed_waits_for_a_hop_of_new_audio():
    """A feed smaller than a hop emits nothing, even with the buffer past its cap."""
    s = _Stream(FakeBackend(hop=BLOCK))
    s.feed(ramp(0, MAX_SAMPLES))                           # fill the buffer, decode once
    assert s.feed(ramp(MAX_SAMPLES, BLOCK // 2)) == []     # no full hop of new audio yet
    assert len(s.feed(ramp(MAX_SAMPLES + BLOCK // 2, BLOCK // 2))) == 1


# ------------------------------------------------------------- defect 2: a real zero confidence
def test_zero_confidence_is_not_read_as_certainty():
    s = _Stream(FakeBackend(confidences={0: 0.0}))
    u = s.feed(ramp(0, BLOCK * 2))[-1]
    assert dict(u.words)["w0"] == 0.0
    assert dict(u.words)["w1"] == 1.0


def test_missing_confidence_still_falls_back_to_one():
    s = _Stream(FakeBackend(confidences={0: None}))
    u = s.feed(ramp(0, BLOCK * 2))[-1]
    assert dict(u.words)["w0"] == 1.0


# ----------------------------------------------------------------- defect 3: the Update sequence
def test_update_seq_defaults_to_zero():
    assert Update(0.0, "").seq == 0


def test_update_positional_construction_keeps_working():
    u = Update(1.0, "hi", [("a", 0.5)], [("b", 0.5)], "es", 12.0)
    assert (u.time, u.text, u.lang, u.compute_ms, u.seq) == (1.0, "hi", "es", 12.0, 0)


# ------------------------------------------------------------------------------ word times
def test_each_word_carries_the_times_the_decoder_aligned_it_to():
    s = _Stream(FakeBackend())
    u = s.feed(ramp(0, BLOCK * 2))[-1]

    assert u.word_times == [(0.0, 0.25), (0.25, 0.5)]
    assert u.word_times_exact


def test_a_word_made_of_several_tokens_spans_from_its_first_token_to_its_last():
    class TwoTokens(FakeBackend):
        def decode(self, audio):
            return Result("hola", [Sentence([Token(" ho", 0.1, 0.2), Token("la", 0.2, 0.35)])])

    u = _Stream(TwoTokens()).feed(ramp(0, BLOCK * 2))[-1]

    assert [w for w, _ in u.words] == ["hola"]
    assert u.word_times == [(0.1, 0.35)]


def test_words_that_left_the_buffer_keep_their_times_from_the_start_of_the_stream():
    s = _Stream(FakeBackend())
    _, total = run(s, feeds=6, size=BLOCK * 2)

    u = s.finish()

    assert len(u.word_times) == len(u.words)
    assert u.word_times[0] == (0.0, 0.25)
    assert u.word_times[11] == (2.75, 3.0)


def test_tokens_with_no_start_of_their_own_make_the_times_approximate():
    class EndsOnly(FakeBackend):
        def decode(self, audio):
            class Ending:
                def __init__(self, text, end):
                    self.text, self.end, self.confidence = text, end, 1.0
            return Result("abrí esto", [Sentence([Ending(" abrí", 0.3), Ending(" esto", 0.5)])])

    u = _Stream(EndsOnly()).feed(ramp(0, BLOCK * 2))[-1]

    assert u.word_times == [(0.0, 0.3), (0.3, 0.5)]
    assert not u.word_times_exact

# ----------------------------------------------------------------- the labels on screen
class ScreenBackend(FakeBackend):
    """Records the hot list every decode was given; a hot list is the words it was made of."""

    def __init__(self):
        super().__init__()
        self.screens: list = []

    def prepare_screen_words(self, words: list[str]) -> tuple[str, ...]:
        return tuple(words)

    def decode(self, audio: np.ndarray, screen=None) -> Result:
        self.screens.append(screen)
        return super().decode(audio)


def test_every_decode_of_an_utterance_gets_the_labels_it_was_given():
    backend = ScreenBackend()
    stream = _ScreenStream(backend)
    stream.prefer(["Bariloche"])

    run(stream, feeds=2)

    assert backend.screens == [("Bariloche",), ("Bariloche",)]


def test_an_utterance_without_labels_decodes_with_none():
    backend = ScreenBackend()

    run(_ScreenStream(backend), feeds=1)

    assert backend.screens == [None]
