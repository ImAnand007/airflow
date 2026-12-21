"""The Windows torch loader reads an MLX affine quantized safetensors file.

The tests build the packed tensors from known values, so they run wherever torch is installed
and never load a model. Where torch is absent the whole module is skipped.
"""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")
save_file = pytest.importorskip("safetensors.torch").save_file

from runtime import weights

ROOT = Path(__file__).resolve().parent.parent.parent


def pack_unsigned(values: np.ndarray, bits: int) -> np.ndarray:
    """The packed uint32 words of `values`, low bits first, as the affine format writes them."""
    flat = np.asarray(values, dtype=np.uint32).reshape(-1)
    total = flat.size
    words = total * bits // 32
    shifts = np.arange(bits, dtype=np.uint32)
    bit_values = ((flat[:, None] >> shifts[None, :]) & 1).astype(np.uint32)
    stream = np.zeros(words * 32, dtype=np.uint32)
    positions = (np.arange(total)[:, None] * bits + np.arange(bits)[None, :]).reshape(-1)
    stream[positions] = bit_values.reshape(-1)
    word_bits = 1 << np.arange(32, dtype=np.uint32)

    return (stream.reshape(words, 32) * word_bits).sum(axis=1, dtype=np.uint32)


def pack_stream(values: np.ndarray, bits: int) -> list[int]:
    """The uint32 words of `values` packed low bits first, built one bit at a time."""
    flat = [int(value) for value in np.asarray(values).reshape(-1)]
    stream = 0
    for index, value in enumerate(flat):
        stream |= value << (index * bits)

    words = len(flat) * bits // 32
    return [(stream >> (word * 32)) & 0xFFFFFFFF for word in range(words)]


def write_model(folder: Path, entries: dict[str, np.ndarray | torch.Tensor]) -> None:
    """Write `entries` as the model.safetensors the loader reads."""
    tensors = {name: value if isinstance(value, torch.Tensor) else torch.as_tensor(value)
               for name, value in entries.items()}

    save_file(tensors, os.path.join(folder, "model.safetensors"))


@dataclass
class FakeWeight:
    values: np.ndarray
    bits: int
    group_size: int
    scales: np.ndarray
    biases: np.ndarray

    def entries(self, name: str) -> dict[str, np.ndarray]:
        """The packed weight, its scales and its biases, keyed for the safetensors file."""
        dimension = self.values.shape[-1]
        leading = self.values.shape[:-1]
        rows = int(np.prod(leading)) if leading else 1
        words = dimension * self.bits // 32
        groups = dimension // self.group_size
        flat = self.values.reshape(rows, dimension)
        packed = np.stack([pack_unsigned(row, self.bits) for row in flat]).reshape(*leading, words)

        return {
            name: packed,
            name + ".scales": np.asarray(self.scales, dtype=np.float32).reshape(*leading, groups),
            name + ".biases": np.asarray(self.biases, dtype=np.float32).reshape(*leading, groups),
        }


@pytest.mark.parametrize("bits", [4, 6, 8])
def test_a_packed_weight_is_restored_with_low_bits_first(tmp_path: Path, bits: int) -> None:
    values = (np.arange(64, dtype=np.uint32) % (1 << bits)).reshape(1, 64)
    weight = FakeWeight(values, bits, 64, np.full((1, 1), 0.5), np.full((1, 1), 1.25))
    write_model(tmp_path, weight.entries("layer.weight"))

    restored = weights.load(str(tmp_path), bits)["layer.weight"]

    assert restored.dtype == torch.float32
    assert restored.shape == (1, 64)
    assert np.array_equal(restored.numpy(), values.astype(np.float32) * 0.5 + 1.25)


def test_a_value_that_straddles_two_words_is_read_whole(tmp_path: Path) -> None:
    values = np.zeros(64, dtype=np.uint32)
    values[5] = 42      # the fifth 6-bit value runs from bit 30 to bit 35, across two words
    values[63] = 63
    weight = FakeWeight(values.reshape(1, 64), 6, 64, np.full((1, 1), 1.0), np.zeros((1, 1)))
    write_model(tmp_path, weight.entries("layer.weight"))

    restored = weights.load(str(tmp_path), 6)["layer.weight"].numpy()[0]

    assert restored[5] == 42.0
    assert restored[63] == 63.0


def test_six_bit_words_from_a_reference_packer_are_restored(tmp_path: Path) -> None:
    values = np.array([[(index * 7 + 3) % 64 for index in range(64)]], dtype=np.uint32)
    words = pack_stream(values, 6)
    write_model(tmp_path, {
        "layer.weight": np.array(words, dtype=np.uint32).reshape(1, 12),
        "layer.weight.scales": np.full((1, 1), 0.5, dtype=np.float32),
        "layer.weight.biases": np.full((1, 1), 0.25, dtype=np.float32),
    })

    restored = weights.load(str(tmp_path), 6)["layer.weight"]

    assert np.array_equal(restored.numpy(), values.astype(np.float32) * 0.5 + 0.25)


def test_each_group_uses_its_own_scale_and_bias(tmp_path: Path) -> None:
    values = (np.arange(64, dtype=np.uint32) % 64).reshape(1, 64)
    weight = FakeWeight(values, 6, 32, np.array([[0.25, 2.0]]), np.array([[0.0, -1.5]]))
    write_model(tmp_path, weight.entries("layer.weight"))

    restored = weights.load(str(tmp_path), 6, 32)["layer.weight"]

    expected = np.concatenate([values[0, :32] * 0.25, values[0, 32:] * 2.0 - 1.5]).astype(np.float32)
    assert np.array_equal(restored.numpy()[0], expected)


def test_a_packed_weight_keeps_its_leading_dimensions(tmp_path: Path) -> None:
    values = (np.arange(3 * 64, dtype=np.uint32) % 64).reshape(3, 64)
    weight = FakeWeight(values, 6, 64, np.full((3, 1), 0.5), np.zeros((3, 1)))
    write_model(tmp_path, weight.entries("layer.weight"))

    restored = weights.load(str(tmp_path), 6)["layer.weight"]

    assert restored.shape == (3, 64)
    assert np.array_equal(restored.numpy(), values.astype(np.float32) * 0.5)


def test_a_parameter_without_scales_is_kept_in_float32(tmp_path: Path) -> None:
    values = (np.arange(64, dtype=np.uint32) % 64).reshape(1, 64)
    weight = FakeWeight(values, 8, 64, np.full((1, 1), 0.5), np.zeros((1, 1)))
    entries = weight.entries("layer.weight")
    entries["norm.weight"] = torch.ones(4, 4, dtype=torch.bfloat16)
    write_model(tmp_path, entries)

    loaded = weights.load(str(tmp_path), 8)

    assert set(loaded) == {"layer.weight", "norm.weight"}
    assert loaded["norm.weight"].dtype == torch.float32
    assert np.array_equal(loaded["norm.weight"].numpy(), np.ones((4, 4), dtype=np.float32))


@pytest.mark.parametrize("words, bits, dimension", [(192, 6, 1024), (192, 8, 768), (256, 8, 1024)])
def test_the_geometry_of_a_real_model_is_read(tmp_path: Path, words: int, bits: int, dimension: int) -> None:
    values = (np.arange(dimension, dtype=np.uint32) % (1 << bits)).reshape(1, dimension)
    groups = dimension // 64
    weight = FakeWeight(values, bits, 64, np.full((1, groups), 0.5), np.zeros((1, groups)))
    entries = weight.entries("embed_tokens.weight")
    assert entries["embed_tokens.weight"].shape == (1, words)
    write_model(tmp_path, entries)

    restored = weights.load(str(tmp_path), bits)["embed_tokens.weight"]

    assert restored.shape == (1, dimension)
    assert np.array_equal(restored.numpy(), values.astype(np.float32) * 0.5)


def test_rows_past_one_chunk_are_all_dequantized(tmp_path: Path) -> None:
    rows, dimension, bits = 1025, 64, 6
    values = (np.arange(rows * dimension, dtype=np.uint32) % 64).reshape(rows, dimension)
    weight = FakeWeight(values, bits, 64, np.full((rows, 1), 0.5), np.zeros((rows, 1)))
    write_model(tmp_path, weight.entries("layer.weight"))

    restored = weights.load(str(tmp_path), bits)["layer.weight"]

    assert restored.shape == (rows, dimension)
    assert np.array_equal(restored.numpy(), values.astype(np.float32) * 0.5)


@pytest.mark.parametrize("bits", [1, 2, 3, 5, 7, 16])
def test_an_unsupported_bit_width_is_refused(tmp_path: Path, bits: int) -> None:
    write_model(tmp_path, {"layer.weight": np.zeros((1, 12), dtype=np.uint32)})

    with pytest.raises(ValueError, match="bit width"):
        weights.load(str(tmp_path), bits)


@pytest.mark.parametrize("group_size", [0, -64])
def test_a_non_positive_group_size_is_refused(tmp_path: Path, group_size: int) -> None:
    write_model(tmp_path, {"layer.weight": np.zeros((1, 12), dtype=np.uint32)})

    with pytest.raises(ValueError, match="group size"):
        weights.load(str(tmp_path), 8, group_size)


def test_a_folder_without_weights_is_refused(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="model.safetensors"):
        weights.load(str(tmp_path), 8)


def test_scales_without_biases_are_refused(tmp_path: Path) -> None:
    values = (np.arange(64, dtype=np.uint32) % 64).reshape(1, 64)
    entries = FakeWeight(values, 6, 64, np.full((1, 1), 0.5), np.zeros((1, 1))).entries("layer.weight")
    del entries["layer.weight.biases"]
    write_model(tmp_path, entries)

    with pytest.raises(ValueError, match="no biases"):
        weights.load(str(tmp_path), 6)


def test_scales_without_a_weight_are_refused(tmp_path: Path) -> None:
    write_model(tmp_path, {"layer.weight.scales": np.ones((1, 1), dtype=np.float32)})

    with pytest.raises(ValueError, match="no matching weight"):
        weights.load(str(tmp_path), 8)


def test_scales_that_do_not_match_the_packed_shape_are_refused(tmp_path: Path) -> None:
    values = (np.arange(64, dtype=np.uint32) % 64).reshape(1, 64)
    entries = FakeWeight(values, 6, 64, np.full((1, 1), 0.5), np.zeros((1, 1))).entries("layer.weight")
    entries["layer.weight.scales"] = np.full((1, 2), 0.5, dtype=np.float32)
    write_model(tmp_path, entries)

    with pytest.raises(ValueError, match="scales shape"):
        weights.load(str(tmp_path), 6)


def test_a_packed_weight_that_is_not_uint32_is_refused(tmp_path: Path) -> None:
    write_model(tmp_path, {
        "layer.weight": np.zeros((1, 12), dtype=np.int32),
        "layer.weight.scales": np.full((1, 1), 0.5, dtype=np.float32),
        "layer.weight.biases": np.zeros((1, 1), dtype=np.float32),
    })

    with pytest.raises(ValueError, match="uint32"):
        weights.load(str(tmp_path), 6)


def test_a_packed_extent_that_is_not_whole_values_is_refused(tmp_path: Path) -> None:
    write_model(tmp_path, {
        "layer.weight": np.zeros((1, 1), dtype=np.uint32),
        "layer.weight.scales": np.full((1, 1), 0.5, dtype=np.float32),
        "layer.weight.biases": np.zeros((1, 1), dtype=np.float32),
    })

    with pytest.raises(ValueError, match="whole number"):
        weights.load(str(tmp_path), 6)


_IMPORT_CHECK = """
import importlib, sys
importlib.import_module("runtime.weights")
leaked = [name for name in ("torch", "safetensors") if name in sys.modules]
if leaked:
    print(",".join(leaked))
    raise SystemExit(1)
"""


def test_importing_the_loader_pulls_no_torch() -> None:
    result = subprocess.run([sys.executable, "-c", _IMPORT_CHECK], cwd=ROOT, capture_output=True, text=True)

    assert result.returncode == 0, result.stdout or result.stderr
