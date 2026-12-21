from __future__ import annotations

import os

import torch

from . import quantized
from .limits import BIASES_SUFFIX, DEFAULT_GROUP_SIZE, SCALES_SUFFIX, WEIGHTS_FILE
from .quantized import Packing, QuantizedWeight


def load_folder(folder: str, bits: int, group_size: int = DEFAULT_GROUP_SIZE) -> dict[str, torch.Tensor]:
    """Read the model in `folder` as float32 CPU tensors, dequantizing what is packed."""
    packing = Packing(bits=bits, group_size=group_size)
    path = os.path.join(folder, WEIGHTS_FILE)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"no {WEIGHTS_FILE} in {folder}")

    return _assemble(_read_file(path), packing)


def _read_file(path: str) -> dict[str, torch.Tensor]:
    from safetensors import safe_open
    with safe_open(path, framework="pt", device="cpu") as handle:
        return {name: handle.get_tensor(name) for name in handle.keys()}


def _assemble(raw: dict[str, torch.Tensor], packing: Packing) -> dict[str, torch.Tensor]:
    restored: dict[str, torch.Tensor] = {}
    for name in list(raw):
        if name.endswith(SCALES_SUFFIX) or name.endswith(BIASES_SUFFIX):
            continue
        restored[name] = _restore(raw, name, packing)

    if raw:
        raise ValueError(f"{sorted(raw)} have no matching weight")

    return restored


def _restore(raw: dict[str, torch.Tensor], name: str, packing: Packing) -> torch.Tensor:
    packed = raw.pop(name)
    scales = raw.pop(name + SCALES_SUFFIX, None)
    if scales is None:
        return _as_float32(packed)

    biases = raw.pop(name + BIASES_SUFFIX, None)
    if biases is None:
        raise ValueError(f"{name} has scales but no biases")

    return quantized.restore_affine(QuantizedWeight(packed, scales, biases), packing)


def _as_float32(tensor: torch.Tensor) -> torch.Tensor:
    if tensor.is_floating_point():
        return tensor.to(torch.float32)

    return tensor
