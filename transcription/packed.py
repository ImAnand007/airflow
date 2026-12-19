"""The project's own pack of the speech weights: the same Parakeet TDT 0.6B v3 model with its
Linear layers already in 8 bits, loaded directly.

The published weights are 2.3 GB and are reduced to 8 bits after loading on every start
(transcription/parakeet.py). This module does that reduction once, when the packed artifact is
built (`tools/scripts/pack_models.py`), and loads it as it is. No torch, no network.

    from . import packed
    packed.pack(source_folder, destination, bits=8)     # the tool
    model = packed.load(destination, bits=8)            # the product
"""
from __future__ import annotations

import json
import os
import shutil

from .parakeet import QUANTIZATION_GROUP_SIZE, _quantize_model

CONFIG_FILE = "config.json"
WEIGHTS_FILE = "model.safetensors"
MARKER_FILE = "packed.json"


def read_marker(folder: str) -> dict | None:
    """What the pack in `folder` says about itself, or None when it is not one."""
    try:
        with open(os.path.join(folder, MARKER_FILE), encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def pack(source: str, destination: str, bits: int) -> dict:
    """Write the model at `source` with its Linear layers in `bits`, plus the marker the loader
    reads, and return the marker. The published folder is left untouched."""
    import mlx.core as mx
    from parakeet_mlx import from_pretrained
    model = from_pretrained(source)
    _quantize_model(model, bits)
    mx.eval(model.parameters())
    os.makedirs(destination, exist_ok=True)
    shutil.copy2(os.path.join(source, CONFIG_FILE), os.path.join(destination, CONFIG_FILE))
    model.save_weights(os.path.join(destination, WEIGHTS_FILE))
    marker = {"bits": bits, "group_size": QUANTIZATION_GROUP_SIZE,
              "source": os.path.basename(os.path.normpath(source))}
    with open(os.path.join(destination, MARKER_FILE), "w", encoding="utf-8") as handle:
        json.dump(marker, handle, indent=1, sort_keys=True)
        handle.write("\n")
    return marker


def load(folder: str, bits: int):
    """The model in `folder`, its Linear layers already quantized: built to that shape and the
    saved weights put in, with no cast afterwards."""
    import mlx.core as mx
    from parakeet_mlx.utils import from_config
    with open(os.path.join(folder, CONFIG_FILE), encoding="utf-8") as handle:
        model = from_config(json.load(handle))
    _quantize_model(model, bits, evaluate=False)
    model.load_weights(os.path.join(folder, WEIGHTS_FILE))
    model.eval()
    mx.eval(model.parameters())
    return model
