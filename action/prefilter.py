"""Shortlist the elements a command could be about, before a language model reads them.

    pre = Prefilter()
    ids = pre.top(snapshot, "sort by name", k=32)      # element ids, in screen order

Labels and commands are embedded with multilingual-e5-small and ranked by cosine similarity.
The encoder runs on MLX with torch as a fallback, and labels are cached by digest.
"""
from __future__ import annotations

import gc
import hashlib
import re
import threading
from collections.abc import Callable
from importlib.util import find_spec

import numpy as np

from runtime import environment
from runtime.snapshot import Element, Snapshot
from runtime.lang import fold

MODEL = "intfloat/multilingual-e5-small"
_WORD = re.compile(r"\w{4,}")
DIM = 384                       # multilingual-e5-small's embedding size
CACHE_MAX = 20000               # labels kept in memory
CACHE_EVICT = 5000              # oldest labels dropped once the cache passes CACHE_MAX


def _identity(text: str) -> str:
    return text


def _digest_label(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _drop(cache: dict[str, np.ndarray], cache_keys: list[str]) -> None:
    for cache_key in cache_keys:
        del cache[cache_key]


def _drop_unused(cache: dict[str, np.ndarray], used: set[str], amount: int) -> None:
    unused = [cache_key for cache_key in cache if cache_key not in used]
    _drop(cache, unused[:amount])


def gather_cached(
    cache: dict[str, np.ndarray],
    texts: list[str],
    embed: Callable[[list[str], str], np.ndarray],
    prefix: str,
    max_size: int = CACHE_MAX,
    evict: int = CACHE_EVICT,
    dim: int = DIM,
    key: Callable[[str], str] = _identity,
) -> np.ndarray:
    """One vector per text, in order, embedding and caching only the missing ones.

    Requested vectors are gathered before eviction, and the cache stays within `max_size`.
    """
    cache_keys = [key(text) for text in texts]
    missing: dict[str, str] = {}
    for text, cache_key in zip(texts, cache_keys):
        if cache_key not in cache and cache_key not in missing:
            missing[cache_key] = text

    if missing:
        vectors = embed(list(missing.values()), prefix)
        for cache_key, vector in zip(missing, vectors):
            cache[cache_key] = np.array(vector, copy=True)

    if texts:
        out = np.stack([cache[cache_key] for cache_key in cache_keys])
    else:
        out = np.zeros((0, dim), dtype=np.float32)

    if len(cache) > max_size:
        used = set(cache_keys)
        _drop_unused(cache, used, max(evict, len(cache) - max_size))
        if len(cache) > max_size:
            _drop_unused(cache, used - set(missing), len(cache) - max_size)
        if len(cache) > max_size:
            _drop(cache, list(cache)[:len(cache) - max_size])
    return out


def keypad_ids(elements: list[Element]) -> set[int]:
    """Retain one available key per digit and operator when a full keypad is present."""
    digits: dict[int, int] = {}
    for element in elements:
        if element.kind != "button" or not element.enabled or element.offscreen:
            continue
        if len(element.label) == 1 and element.label.isdecimal():
            digits.setdefault(int(element.label), element.id)

    if len(digits) < 10:
        return set()

    from runtime.fast import config
    settings = config().get("keypad") or {}
    named = {fold(str(word)) for key in ("equals", "decimal", "operators") for word in settings.get(key) or []}
    operators: dict[str, int] = {}
    for element in elements:
        if element.kind != "button" or not element.enabled or element.offscreen:
            continue
        label = fold(element.label)
        if label in named:
            operators.setdefault(label, element.id)

    return set(digits.values()) | set(operators.values())


def has_mlx(lookup: Callable[[str], object | None] = find_spec) -> bool:
    """Whether this machine has MLX, the default the encoder runs on."""
    return lookup("mlx") is not None and lookup("mlx.core") is not None


def selector_identity(element: Element) -> tuple[str, str, str, bool, bool]:
    """Return the attributes that distinguish available controls in the local prompt."""
    return element.kind, element.label, element.shortcut, element.marked, element.focused


def _candidates(snapshot: Snapshot) -> list[Element]:
    elements = [element for element in snapshot.elements
                if element.label or element.kind in ("textfield", "textarea", "searchfield")]
    if not any(element.offscreen for element in elements):
        return elements

    visible = {selector_identity(element) for element in elements if element.enabled and not element.offscreen}
    return [element for element in elements if not element.offscreen or selector_identity(element) not in visible]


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
        """Return one vector per label in order, caching vectors by label digest."""
        # One at a time: a screen being embedded ahead of time (runtime/live.py primes the page it
        # just waited for) is finished, not repeated, by the decision that needs it.
        with self._labels_lock:
            return gather_cached(self.cache, texts, self._embed, "passage: ", key=_digest_label)

    def similarities(self, command: str, labels: list[str]) -> list[float]:
        """Return raw multilingual cosine similarities in screen order."""
        vectors = self.labels(labels)
        query = self._embed([command], "query: ")[0]

        return (vectors @ query).tolist()

    def _scores(self, texts: list[str], command: str) -> np.ndarray:
        unique = list(dict.fromkeys(texts))
        scores = self.labels(unique) @ self._embed([command], "query: ")[0]
        words = set(_WORD.findall(fold(command)))
        if words:
            overlap = [len(words.intersection(_WORD.findall(fold(text)))) for text in unique]
            scores = scores + 0.08 * np.asarray(overlap, dtype=np.float32)

        if len(unique) == len(texts):
            return scores

        by_label = dict(zip(unique, scores, strict=True))
        return np.fromiter(map(by_label.__getitem__, texts), dtype=scores.dtype, count=len(texts))

    def top(self, snap: Snapshot, command: str, k: int = 32, keep: tuple[int, ...] = ()) -> list[int]:
        """Shortlist by similarity, breaking ties by availability and then screen order."""
        candidates = _candidates(snap)
        chosen = set(keep)
        if len(candidates) <= k:
            chosen.update(element.id for element in candidates)
        else:
            scores = self._scores([f"{element.kind} {element.label}" for element in candidates], command)
            unavailable = [element.offscreen or not element.enabled for element in candidates]
            order = np.lexsort((unavailable, -scores))
            chosen.update(candidates[index].id for index in order[:k])
            chosen.update(keypad_ids(candidates))

        return [element.id for element in snap.elements if element.focused or element.id in chosen]
