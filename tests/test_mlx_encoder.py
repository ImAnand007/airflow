"""The prefilter's encoder reads a quantized pack the same way it reads plain weights.

MLX is macOS-only, so the test is skipped where it is not installed; it uses tiny tensors and
never loads a model.
"""
import numpy as np
import pytest
from safetensors.numpy import save_file

from action.mlx_encoder import _read_weights


def _mlx():
    return pytest.importorskip("mlx.core")


def test_a_packed_weight_is_restored_to_its_shape_and_values(tmp_path):
    mx = _mlx()
    weights = np.random.RandomState(0).randn(128, 128).astype(np.float32)
    weight, scales, biases = mx.quantize(mx.array(weights), group_size=64, bits=8)
    path = str(tmp_path / "model.safetensors")
    save_file({"layer.weight": np.asarray(weight), "layer.weight.scales": np.asarray(scales),
               "layer.weight.biases": np.asarray(biases)}, path)

    loaded = _read_weights(mx, path, {"group_size": 64, "bits": 8})

    restored = np.array(loaded["layer.weight"])
    assert set(loaded) == {"layer.weight"}
    assert restored.dtype == np.float32 and restored.shape == (128, 128)
    assert np.abs(restored - weights).max() < 0.05


def test_a_weight_without_scales_is_read_as_it_is(tmp_path):
    mx = _mlx()
    path = str(tmp_path / "model.safetensors")
    save_file({"norm.weight": np.ones((4, 4), dtype=np.float16)}, path)

    loaded = _read_weights(mx, path, {"group_size": 64, "bits": 8})

    assert loaded["norm.weight"].dtype == mx.float32
    assert np.array_equal(np.array(loaded["norm.weight"]), np.ones((4, 4), dtype=np.float32))
