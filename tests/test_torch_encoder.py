"""A packed prefilter cannot be read without MLX: the torch fallback says so instead of loading
weights transformers does not understand."""
import json

import pytest

from action.torch_encoder import TorchEncoder, _is_packed


def test_a_packed_folder_is_refused(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"quantization": {"group_size": 64, "bits": 8}}))

    with pytest.raises(RuntimeError, match="packed for MLX"):
        TorchEncoder(str(tmp_path))


def test_a_folder_without_the_block_is_not_packed(tmp_path):
    (tmp_path / "config.json").write_text("{}")

    assert _is_packed(str(tmp_path)) is False


def test_a_missing_config_is_not_packed(tmp_path):
    assert _is_packed(str(tmp_path)) is False
