"""Shortlist the elements a command could be about, before any language model reads them.

    pre = Prefilter()
    ids = pre.top(snapshot, "sort by name", k=32)      # element ids, in screen order

Element labels and the command are embedded with a small multilingual model
(intfloat/multilingual-e5-small, MIT, 118M parameters) and ranked by cosine similarity, plus a
small bonus for shared words. The command can be in one language and the labels in another.
The encoder runs on MLX (action/mlx_encoder.py); torch (action/torch_encoder.py) is only the
fallback for a machine that has it and no MLX. Label embeddings are cached by text, so a screen
costs about 50 ms the first time and almost nothing afterwards. Measured on screens never seen
(training.eval_selector prints it): the right element is among the top 32 for about 96% of
Spanish and 91% of English commands.
"""
from __future__ import annotations

import gc
import re
import threading

import numpy as np

from runtime import environment
from runtime.axtree import Snapshot
from runtime.lang import fold

MODEL = "intfloat/multilingual-e5-small"
_WORD = re.compile(r"\w{4,}")
DIM = 384                       # multilingual-e5-small's embedding size
CACHE_MAX = 20000               # labels kept in memory
CACHE_EVICT = 5000              # oldest labels dropped once the cache passes CACHE_MAX


def gather_cached(cache: dict[str, np.ndarray], texts: list[str], embed, prefix: str,
                  max_size: int = CACHE_MAX, evict: int = CACHE_EVICT, dim: int = DIM) -> np.ndarray:
    """One vector per text, in order, embedding and caching only the missing ones.

    The vectors this call needs are gathered before any key is evicted. Eviction used to run
    between embedding and stacking, so a screen holding the oldest cached label next to a new
    one could raise `KeyError` on its own input. Only keys this call does not use are dropped.
    """
    new = [t for t in dict.fromkeys(texts) if t not in cache]
    for t, e in zip(new, embed(new, prefix)):
        cache[t] = e
    out = np.stack([cache[t] for t in texts]) if texts else np.zeros((0, dim), dtype=np.float32)
    if len(cache) > max_size:
        used = set(texts)
        for t in [k for k in cache if k not in used][:evict]:
            del cache[t]
    return out


def keypad_ids(els) -> set:
    """On a keypad every digit, the decimal point and the equals key are candidates: a number is
    several presses, and the words of the command ("quince por doce") name none of the keys."""
    digits = {e.id for e in els if e.kind == "button" and len(e.label) == 1 and e.label.isdigit()}
    if len(digits) < 10:
        return set()
    from runtime.fast import config
    cfg = config().get("keypad") or {}
    named = {fold(str(x)) for key in ("equals", "decimal", "operators") for x in cfg.get(key) or []}
    return digits | {e.id for e in els if e.kind == "button" and fold(e.label) in named}


def has_mlx() -> bool:
    """Whether this machine has MLX, the default the encoder runs on."""
    import importlib.util
    return importlib.util.find_spec("mlx.core") is not None


class Prefilter:
    def __init__(self, model: str | None = None, device: str | None = None):
        from runtime import models
        tuned = models.path("prefilter")           # training/train_prefilter.py; a light build fetched it
        model = model or environment.variable("PREFILTER") or tuned or MODEL
        self.model = model
        from runtime import mem
        self.device = device if device is not None else mem.prefilter_device()
        self._lock = threading.Lock()
        self._labels_lock = threading.Lock()
        self.net = None
        self.cache: dict[str, np.ndarray] = {}
        self.ensure()
        self._embed(["warm up"], "query: ")

    def _build(self):
        """The encoder for this machine: MLX when it is installed, torch only as the fallback."""
        if has_mlx():
            from .mlx_encoder import MlxEncoder
            return MlxEncoder(self.model)
        from .torch_encoder import TorchEncoder
        return TorchEncoder(self.model, self.device)

    def ensure(self):
        """Load the encoder if it was let go, and return it."""
        with self._lock:
            if self.net is None:
                self.net = self._build()
            return self.net

    def release(self) -> bool:
        """Drop the encoder, keeping the label cache. False when there was nothing to let go."""
        with self._lock:
            if self.net is None:
                return False
            self.net = None
            gc.collect()
            return True

    def _embed(self, texts: list[str], prefix: str) -> np.ndarray:
        return self.ensure().embed(texts, prefix)

    def labels(self, texts: list[str]) -> np.ndarray:
        # One at a time: a screen being embedded ahead of time (runtime/live.py primes the page it
        # just waited for) is finished, not repeated, by the decision that needs it.
        with self._labels_lock:
            return gather_cached(self.cache, texts, self._embed, "passage: ")

    def top(self, snap: Snapshot, command: str, k: int = 32, keep: tuple = ()) -> list[int]:
        """Ids of the k elements closest to the command, plus `keep` and the focused element,
        in screen order."""
        els = [e for e in snap.elements if e.label or e.kind in ("textfield", "textarea", "searchfield")]
        if len(els) <= k:
            return [e.id for e in els]
        texts = [f"{e.kind} {e.label}" for e in els]
        sim = self.labels(texts) @ self._embed([command], "query: ")[0]
        qw = set(_WORD.findall(fold(command)))
        if qw:
            sim = sim + np.array([0.08 * len(qw & set(_WORD.findall(fold(t)))) for t in texts], dtype=np.float32)
        chosen = {els[j].id for j in np.argsort(-sim)[:k]} | set(keep) | {e.id for e in els if e.focused}
        chosen |= keypad_ids(els)
        return [e.id for e in els if e.id in chosen]
