"""The streaming speech-to-text interface every backend implements.

    stream = backend.stream()
    for chunk in mic:                      # 16 kHz mono float32, 80 ms chunks (any size works)
        for u in stream.feed(chunk):
            u.text, u.words, u.lang, u.word_times ...
    last = stream.finish()

An Update is the whole transcript so far, so a later update can correct an earlier one.
"""
from __future__ import annotations

from dataclasses import dataclass, field

SR = 16000
CHUNK = 1280          # 80 ms


@dataclass
class Update:
    time: float                                   # seconds of audio heard
    text: str
    words: list = field(default_factory=list)     # [(word, confidence)]; the last may be unfinished
    guess: list = field(default_factory=list)     # [(word, confidence)] expected next words
    lang: str = ""                                # detected (or configured) language code
    compute_ms: float = 0.0                       # what this update cost
    seq: int = 0                                  # 1, 2, 3, ... for each new decode; 0 before the first
    word_times: list = field(default_factory=list)  # [(start, end)] per word, seconds of the stream's audio; [] untimed
    word_times_exact: bool = False                # the decoder timed every word itself (not spread by length)
    token_floor: float = 0.0


class Backend:
    name = ""
    languages: tuple = ()

    def stream(self):
        raise NotImplementedError
