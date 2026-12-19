"""The trigger: is the command heard so far complete enough to act on?

A tiny multilingual classifier over hashed character n-grams of the transcript (plus its last
words and its language): logistic regression, a few hundred kilobytes, well under a
millisecond per call. It is trained on commands cut at different points
(training/train_trigger.py). The runtime uses it to stop waiting for more silence: when it says
"act" and a short pause follows, the command is treated as finished.
"""
from __future__ import annotations

import os
import zlib

import numpy as np

from runtime.lang import ROOT, fold

DIM = 1 << 17
PATH = os.path.join(ROOT, "action", "weights", "trigger.npz")


def features(text: str, lang: str) -> np.ndarray:
    """Indices of the active hashed features."""
    t = " ".join(fold(text).split())
    words = t.split()
    feats = [f"L:{lang}", f"n:{min(len(words), 12)}"]
    s = f"^{t}$"
    for n in (2, 3, 4, 5):
        feats += [f"c{n}:{s[i:i + n]}" for i in range(len(s) - n + 1)]
    for k in (1, 2, 3):
        if len(words) >= k:
            feats.append(f"e{k}:{' '.join(words[-k:])}")        # how it ends matters most
    if words:
        feats.append(f"f:{words[0]}")
        feats += [f"w:{w}" for w in words]
        feats += [f"{lang}|e1:{words[-1]}"]
    return np.unique(np.fromiter((zlib.crc32(f.encode()) % DIM for f in feats), dtype=np.int64))


class Trigger:
    def __init__(self, path: str = PATH):
        d = np.load(path)
        self.w, self.b = d["w"], float(d["b"])

    def act_probability(self, text: str, lang: str) -> float:
        z = float(self.w[features(text, lang)].sum() + self.b)
        return 1.0 / (1.0 + np.exp(-z))

    def act_now(self, text: str, lang: str, threshold: float = 0.8) -> bool:
        return bool(text.strip()) and self.act_probability(text, lang) >= threshold


def load() -> Trigger | None:
    return Trigger() if os.path.exists(PATH) else None
