from __future__ import annotations

from dataclasses import dataclass
from math import prod

import torch

from .limits import BITS_PER_WORD, DEFAULT_GROUP_SIZE, ROW_CHUNK, SUPPORTED_BITS


def check_bit_width(bits: int) -> None:
    """Reject a bit width the packed affine format does not define."""
    if bits not in SUPPORTED_BITS:
        raise ValueError(f"unsupported bit width {bits}, expected one of {list(SUPPORTED_BITS)}")


def unpacked_extent(words: int, bits: int) -> int:
    """How many values a last dimension of `words` uint32 words holds at `bits`."""
    check_bit_width(bits)
    if words <= 0:
        raise ValueError("a packed weight needs at least one word")
    if words * BITS_PER_WORD % bits:
        raise ValueError(f"{words} words do not hold a whole number of {bits}-bit values")
    return words * BITS_PER_WORD // bits


def group_count(total: int, group_size: int) -> int:
    """How many groups of `group_size` values `total` values divide into."""
    if group_size <= 0:
        raise ValueError(f"group size {group_size} must be positive")
    if total % group_size:
        raise ValueError(f"{total} values do not divide into groups of {group_size}")
    return total // group_size


@dataclass(frozen=True)
class Packing:
    """The bit width and group size a model was packed with."""

    bits: int
    group_size: int = DEFAULT_GROUP_SIZE

    def __post_init__(self) -> None:
        check_bit_width(self.bits)
        if self.group_size <= 0:
            raise ValueError(f"group size {self.group_size} must be positive")


@dataclass(frozen=True)
class QuantizedWeight:
    """A packed uint32 weight next to the scales and biases of its groups."""

    packed: torch.Tensor
    scales: torch.Tensor
    biases: torch.Tensor


def unpack_unsigned(packed: torch.Tensor, bits: int) -> torch.Tensor:
    """The unsigned values of a packed uint32 bitstream, low bits first.

    A value whose bits run past a word boundary takes the rest from the next word.
    """
    words = int(packed.shape[-1])
    total = unpacked_extent(words, bits)
    starts = torch.arange(total, dtype=torch.int64) * bits
    word_index = starts // BITS_PER_WORD
    offset = starts % BITS_PER_WORD
    carry = (BITS_PER_WORD - offset) % BITS_PER_WORD
    mask = (1 << bits) - 1
    as_integer = packed.to(torch.int64)
    low = (as_integer.index_select(-1, word_index) >> offset) & mask
    high = (as_integer.index_select(-1, torch.clamp(word_index + 1, max=words - 1)) << carry) & mask
    return torch.where((offset + bits) > BITS_PER_WORD, low | high, low)


def restore_affine(weight: QuantizedWeight, packing: Packing) -> torch.Tensor:
    """The packed weight as float32, each group restored as `scale * value + bias`.

    Rows are dequantized in chunks, so the packed words and their integer copies never all
    become one tensor at once.
    """
    total, groups = _checked_layout(weight, packing)
    words = int(weight.packed.shape[-1])
    rows = prod(weight.packed.shape[:-1])
    packed = weight.packed.reshape(rows, words)
    scales = weight.scales.to(torch.float32).reshape(rows, groups)
    biases = weight.biases.to(torch.float32).reshape(rows, groups)
    restored = torch.empty((rows, total), dtype=torch.float32)

    for start in range(0, rows, ROW_CHUNK):
        stop = min(start + ROW_CHUNK, rows)
        values = unpack_unsigned(packed[start:stop], packing.bits)
        grouped = values.reshape(stop - start, groups, packing.group_size).to(torch.float32)
        restored[start:stop] = (grouped * scales[start:stop].unsqueeze(-1)
                                + biases[start:stop].unsqueeze(-1)).reshape(stop - start, total)

    return restored.reshape(*weight.packed.shape[:-1], total)


def _checked_layout(weight: QuantizedWeight, packing: Packing) -> tuple[int, int]:
    if weight.packed.dtype != torch.uint32:
        raise ValueError(f"a packed weight must be uint32, got {weight.packed.dtype}")
    if not weight.scales.is_floating_point() or not weight.biases.is_floating_point():
        raise ValueError("scales and biases must be floating point")
    total = unpacked_extent(int(weight.packed.shape[-1]), packing.bits)
    groups = group_count(total, packing.group_size)
    expected = tuple(weight.packed.shape[:-1]) + (groups,)
    if tuple(weight.scales.shape) != expected:
        raise ValueError(f"scales shape {tuple(weight.scales.shape)} does not match {expected}")
    if tuple(weight.biases.shape) != expected:
        raise ValueError(f"biases shape {tuple(weight.biases.shape)} does not match {expected}")
    return total, groups
