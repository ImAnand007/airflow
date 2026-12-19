from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from action.embedding_batches import EmbeddingBatch, effective_length, plan_embedding_batches
from action.mlx_encoder import MlxEncoder


def _mask(length: int, width: int, left: int = 0) -> list[int]:
    bits = [0] * width
    for position in range(left, left + length):
        bits[position] = 1

    return bits


def _encoded_row(index: int, mask: list[int]) -> SimpleNamespace:
    ids = [(index + 1) * 100 + position for position in range(len(mask))]
    return SimpleNamespace(ids=ids, attention_mask=mask)


def _fake_forward(ids: np.ndarray, mask: np.ndarray) -> np.ndarray:
    width = ids.shape[1]
    positions = np.arange(1, width + 1, dtype=np.float32)[None, :]
    active = ids.astype(np.float32) * mask
    weighted = (active * positions).sum(axis=1, keepdims=True)
    total = active.sum(axis=1, keepdims=True)
    attended = mask.sum(axis=1, keepdims=True)
    return np.concatenate([weighted, total, attended], axis=1).astype(np.float32)


class _FakeMx:
    int32 = np.int32
    float32 = np.float32

    def array(self, values: object, dtype: object = None) -> np.ndarray:
        return np.array(values, dtype=dtype)

    def concatenate(self, arrays: list[np.ndarray], axis: int = 0) -> np.ndarray:
        return np.concatenate(arrays, axis=axis)

    def take(self, array: np.ndarray, indices: np.ndarray, axis: int = 0) -> np.ndarray:
        return np.take(array, indices, axis=axis)


class _FakeEncoder(MlxEncoder):
    def __init__(self) -> None:
        self.mx = _FakeMx()
        self.widths: list[int] = []

    def _forward(self, ids: np.ndarray, mask: np.ndarray) -> np.ndarray:
        self.widths.append(ids.shape[1])
        return _fake_forward(ids, mask)


def _expected_embedding(encoded: list[SimpleNamespace]) -> np.ndarray:
    ids = np.array([row.ids for row in encoded], dtype=np.int32)
    mask = np.array([row.attention_mask for row in encoded], dtype=np.float32)
    return _fake_forward(ids, mask)


def test_effective_length_keeps_left_zero_positions() -> None:
    assert effective_length([0, 0, 1, 1, 0, 0]) == 4


def test_effective_length_keeps_internal_zero_positions() -> None:
    assert effective_length([1, 0, 1, 0, 0]) == 3


def test_effective_length_keeps_an_all_zero_mask_at_one_position() -> None:
    assert effective_length([0, 0, 0]) == 1


def test_plan_returns_no_batches_for_no_rows() -> None:
    assert plan_embedding_batches([]) == []


def test_plan_keeps_one_pass_for_small_mixed_inputs() -> None:
    masks = [_mask(4, 12) for _ in range(6)] + [_mask(12, 12) for _ in range(2)]

    batches = plan_embedding_batches(masks)

    assert batches == [EmbeddingBatch(tuple(range(8)), 12)]


def test_plan_trims_trailing_padding_in_one_pass_for_uniform_labels() -> None:
    masks = [[1, 1, 1, 0, 0] for _ in range(64)]

    batches = plan_embedding_batches(masks)

    assert batches == [EmbeddingBatch(tuple(range(64)), 3)]


def test_plan_keeps_one_pass_when_bucketing_saves_little_work() -> None:
    masks = [_mask(8, 9) for _ in range(32)] + [_mask(9, 9) for _ in range(32)]

    batches = plan_embedding_batches(masks)

    assert batches == [EmbeddingBatch(tuple(range(64)), 9)]


def test_plan_buckets_mixed_labels_without_dropping_duplicate_indices() -> None:
    masks = [_mask(6, 40) for _ in range(72)]
    long_indices = (0, 7, 33, 64, 71)
    for index in long_indices:
        masks[index] = _mask(40, 40)
    masks[50] = masks[2]
    masks[60] = masks[7]

    batches = plan_embedding_batches(masks)

    covered = [index for batch in batches for index in batch.indices]
    assert [batch.width for batch in batches] == [6, 40]
    assert batches[1].indices == (0, 7, 33, 60, 64, 71)
    assert sorted(covered) == list(range(72))


def test_mixed_batches_preserve_order_duplicates_dtype_and_equivalence() -> None:
    masks = [_mask(6, 40) for _ in range(72)]
    for index in (0, 7, 33, 64, 71):
        masks[index] = _mask(40, 40)
    encoded = [_encoded_row(index, mask) for index, mask in enumerate(masks)]
    encoded[50] = encoded[2]
    encoded[60] = encoded[7]
    encoder = _FakeEncoder()

    batched = encoder._forward_batches(encoded)

    assert encoder.widths == [6, 40]
    assert batched.dtype == np.float32
    np.testing.assert_array_equal(batched, _expected_embedding(encoded))


def test_unusual_masks_keep_positions_and_values_across_batches() -> None:
    masks = [_mask(6, 40) for _ in range(56)]
    masks[0] = [0, 0, 1, 1, 1, 1] + [0] * 34
    masks[9] = [1, 0, 1, 1] + [0] * 36
    masks[20] = [0] * 40
    for index in range(56, 64):
        masks.append(_mask(40, 40))
    encoded = [_encoded_row(index, mask) for index, mask in enumerate(masks)]
    encoder = _FakeEncoder()

    batched = encoder._forward_batches(encoded)

    assert encoder.widths == [6, 40]
    assert batched.dtype == np.float32
    np.testing.assert_array_equal(batched, _expected_embedding(encoded))
