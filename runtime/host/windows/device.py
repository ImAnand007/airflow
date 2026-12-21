from __future__ import annotations

AUTO = "auto"
CPU = "cpu"
CUDA = "cuda"
MPS = "mps"


def _is_usable(backend: object) -> bool:
    is_available = getattr(backend, "is_available", None)

    return callable(is_available) and bool(is_available())


def has_cuda(torch_module: object) -> bool:
    """Whether torch reports a CUDA device it can run on.

    Only availability is asked. Memory is never inspected, reserved or assumed, so a graphics
    device that is reported but cannot allocate falls back to the processor when the model is
    placed on it.

    Args:
        torch_module: the imported torch module.

    Returns:
        True when torch reports a usable CUDA device.
    """
    return _is_usable(getattr(torch_module, "cuda", None))


def has_mps(torch_module: object) -> bool:
    """Whether torch reports a Metal device it can run on.

    Args:
        torch_module: the imported torch module.

    Returns:
        True when torch reports a usable Metal device.
    """
    backends = getattr(torch_module, "backends", None)

    return _is_usable(getattr(backends, "mps", None))


def select_device(torch_module: object, requested: str = AUTO) -> str:
    """The torch device an optional model runs on: the requested one when torch can run there,
    the processor otherwise.

    Args:
        torch_module: the imported torch module.
        requested: "auto" for the fastest usable device, "cuda" or "mps" to ask for that device,
            "cpu" to stay on the processor.

    Returns:
        "cuda", "mps" or "cpu"; anything unrecognised stays on the processor.
    """
    if requested == CPU:
        return CPU

    if requested == CUDA:
        return CUDA if has_cuda(torch_module) else CPU

    if requested == MPS:
        return MPS if has_mps(torch_module) else CPU

    if requested == AUTO:
        return _fastest_device(torch_module)

    return CPU


def _fastest_device(torch_module: object) -> str:
    if has_mps(torch_module):
        return MPS

    if has_cuda(torch_module):
        return CUDA

    return CPU


def select_dtype(torch_module: object, device: str) -> object:
    """Half precision on a graphics device, full precision on the processor.

    Args:
        torch_module: the imported torch module.
        device: "cuda", "mps" or "cpu".

    Returns:
        torch.float16 for a graphics device, torch.float32 for the processor.
    """
    if device == CPU:
        return torch_module.float32

    return torch_module.float16
