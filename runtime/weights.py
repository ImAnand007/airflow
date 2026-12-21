from __future__ import annotations

from typing import TYPE_CHECKING

from .tensorpack.limits import DEFAULT_GROUP_SIZE

if TYPE_CHECKING:
    import torch


def load(folder: str, bits: int, group_size: int = DEFAULT_GROUP_SIZE) -> dict[str, torch.Tensor]:
    """Load the model in `folder` as float32 CPU tensors.

    A weight written in MLX's affine format (a packed uint32 tensor next to its `scales` and
    `biases`) is dequantized; every other parameter is kept, floating ones in float32. torch and
    safetensors are imported on the first call.

    Args:
        folder: Folder holding `model.safetensors`.
        bits: Bit width the weights were packed with, one of 4, 6 or 8.
        group_size: Number of values each scale and bias covers.

    Returns:
        Each parameter by name, on the CPU.

    Raises:
        FileNotFoundError: The folder holds no `model.safetensors`.
        ValueError: The bit width, a shape or a packed weight is not one this format defines.
    """
    from .tensorpack import read

    return read.load_folder(folder, bits, group_size)
