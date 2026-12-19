from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

MINIMUM_BUCKETING_LABELS = 32
BUCKET_WIDTH_STEP = 8
MINIMUM_SAVED_FRACTION = 0.25


@dataclass(frozen=True)
class EmbeddingBatch:
    indices: tuple[int, ...]
    width: int


def effective_length(attention_mask: Sequence[int]) -> int:
    """Return the width through the last attended token, keeping masked rows at one position."""
    for position in range(len(attention_mask) - 1, -1, -1):
        if attention_mask[position]:
            return position + 1

    return 1


def plan_embedding_batches(attention_masks: Sequence[Sequence[int]]) -> list[EmbeddingBatch]:
    """Group tokenized rows into a few passes that trim safe masked right padding.

    Args:
        attention_masks: Padded attention masks sharing one width.

    Returns:
        Passes covering every row index once, in ascending order within each pass.
    """
    if not attention_masks:
        return []

    lengths = [effective_length(mask) for mask in attention_masks]
    maximum_width = max(lengths)
    all_indices = tuple(range(len(attention_masks)))

    if len(attention_masks) < MINIMUM_BUCKETING_LABELS or min(lengths) == maximum_width:
        return [EmbeddingBatch(all_indices, maximum_width)]

    grouped = _group_indices_by_width(lengths, maximum_width)

    if len(grouped) == 1:
        return [EmbeddingBatch(all_indices, maximum_width)]

    batches = [
        EmbeddingBatch(tuple(indices), max(lengths[index] for index in indices))
        for _, indices in sorted(grouped.items())
    ]

    if not _saves_work(lengths, batches):
        return [EmbeddingBatch(all_indices, maximum_width)]

    return batches


def _group_indices_by_width(lengths: Sequence[int], maximum_width: int) -> dict[int, list[int]]:
    grouped: dict[int, list[int]] = {}
    for index, length in enumerate(lengths):
        grouped.setdefault(_bucket_width(length, maximum_width), []).append(index)

    return grouped


def _bucket_width(length: int, maximum_width: int) -> int:
    rounded = ((length + BUCKET_WIDTH_STEP - 1) // BUCKET_WIDTH_STEP) * BUCKET_WIDTH_STEP
    return min(rounded, maximum_width)


def _saves_work(lengths: Sequence[int], batches: Sequence[EmbeddingBatch]) -> bool:
    full_tokens = len(lengths) * max(lengths)
    batched_tokens = sum(len(batch.indices) * batch.width for batch in batches)
    return batched_tokens <= full_tokens * (1.0 - MINIMUM_SAVED_FRACTION)
