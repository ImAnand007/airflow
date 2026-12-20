from __future__ import annotations

import hashlib
import threading

import numpy as np

from action.prefilter import Prefilter, gather_cached


def _vectors(texts: list[str]) -> np.ndarray:
    if not texts:
        return np.zeros((0, 2), dtype=np.float32)
    return np.array([[float(sum(map(ord, text))), float(len(text))] for text in texts], dtype=np.float32)


class RecordingEmbed:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], str]] = []

    def embed(self, texts: list[str], prefix: str) -> np.ndarray:
        self.calls.append((list(texts), prefix))
        return _vectors(texts)

    def __call__(self, texts: list[str], prefix: str) -> np.ndarray:
        return self.embed(texts, prefix)


def _prefilter_with(encoder: RecordingEmbed) -> Prefilter:
    prefilter = Prefilter.__new__(Prefilter)
    prefilter.net = encoder
    prefilter._lock = threading.Lock()
    prefilter._labels_lock = threading.Lock()
    prefilter.cache = {}
    return prefilter


def test_missing_duplicate_labels_are_embedded_once_in_first_seen_order() -> None:
    embed = RecordingEmbed()
    cache: dict[str, np.ndarray] = {}
    texts = ["beta", "alpha", "beta", "gamma", "alpha"]

    out = gather_cached(cache, texts, embed, "passage: ", dim=2)

    assert embed.calls == [(["beta", "alpha", "gamma"], "passage: ")]
    assert out.shape == (5, 2)

    for index, text in enumerate(texts):
        np.testing.assert_array_equal(out[index], _vectors([text])[0])


def test_cached_hits_are_reused_without_embedding_and_keep_order() -> None:
    stored = np.array([7.0, 8.0], dtype=np.float32)
    cache = {"cached": stored}
    embed = RecordingEmbed()

    out = gather_cached(cache, ["new", "cached", "new"], embed, "passage: ", dim=2)

    assert embed.calls == [(["new"], "passage: ")]
    assert out.shape == (3, 2)
    assert cache["cached"] is stored
    np.testing.assert_array_equal(out[1], stored)
    np.testing.assert_array_equal(out[0], out[2])


def test_hard_cap_holds_when_many_unique_labels_arrive() -> None:
    cache = {f"old {index}": _vectors([f"old {index}"])[0] for index in range(4)}
    texts = [f"new {index}" for index in range(25)]
    embed = RecordingEmbed()

    out = gather_cached(cache, texts, embed, "passage: ", max_size=4, evict=2, dim=2)

    assert out.shape == (25, 2)
    assert len(cache) == 4
    assert set(cache) == set(texts[-4:])

    for index, text in enumerate(texts):
        np.testing.assert_array_equal(out[index], _vectors([text])[0])


def test_eviction_prefers_requested_labels_and_cached_hits_over_unused_ones() -> None:
    cache = {f"old {index}": _vectors([f"old {index}"])[0] for index in range(5)}
    stored = cache["old 0"]
    embed = RecordingEmbed()

    out = gather_cached(cache, ["old 0", "brand new"], embed, "passage: ", max_size=2, evict=1, dim=2)

    assert out.shape == (2, 2)
    assert set(cache) == {"old 0", "brand new"}
    assert cache["old 0"] is stored


def test_eviction_keeps_cached_hits_when_current_labels_exceed_capacity() -> None:
    cache = {"hit": _vectors(["hit"])[0]}
    embed = RecordingEmbed()

    gather_cached(cache, ["hit", "new one", "new two"], embed, "passage: ", max_size=2, evict=1, dim=2)

    assert len(cache) == 2
    assert "hit" in cache
    assert "new one" not in cache
    assert "new two" in cache


def test_cache_entries_do_not_share_an_embedding_batch_backing_array() -> None:
    backing = np.arange(20_000, dtype=np.float32).reshape(5_000, 4)

    def embed(texts: list[str], prefix: str) -> np.ndarray:
        return backing[: len(texts), :2]

    cache: dict[str, np.ndarray] = {}

    gather_cached(cache, ["first", "second"], embed, "passage: ", max_size=1, evict=1, dim=2)

    assert len(cache) == 1
    for entry in cache.values():
        assert entry.base is None
        assert entry.flags.owndata
        assert not np.shares_memory(entry, backing)


def test_prefilter_caches_labels_by_digest_without_retaining_plaintext() -> None:
    encoder = RecordingEmbed()
    prefilter = _prefilter_with(encoder)
    label = "Transfer savings to account 1234"

    out = prefilter.labels([label, label])

    digest = hashlib.sha256(label.encode("utf-8")).hexdigest()
    assert set(prefilter.cache) == {digest}
    assert label not in prefilter.cache
    assert all(label not in cache_key for cache_key in prefilter.cache)
    assert encoder.calls == [([label], "passage: ")]
    assert out.shape == (2, 2)
    np.testing.assert_array_equal(out[0], _vectors([label])[0])

    second = prefilter.labels([label])

    assert len(encoder.calls) == 1
    np.testing.assert_array_equal(second[0], out[0])


def test_gather_cached_keeps_plaintext_keys_for_generic_callers() -> None:
    cache: dict[str, np.ndarray] = {}
    embed = RecordingEmbed()

    gather_cached(cache, ["plain label"], embed, "passage: ", dim=2)

    assert set(cache) == {"plain label"}


def test_empty_texts_return_empty_matrix_of_requested_dimension() -> None:
    embed = RecordingEmbed()

    out = gather_cached({}, [], embed, "passage: ", dim=3)

    assert out.shape == (0, 3)
    assert embed.calls == []


def test_missing_parent_package_allows_the_fallback_encoder() -> None:
    from action.prefilter import has_mlx

    def lookup(name: str) -> None:
        if "." in name:
            raise ModuleNotFoundError(name)
        return None

    assert not has_mlx(lookup)
