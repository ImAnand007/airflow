from __future__ import annotations

CUDA = "cuda"
CPU = "cpu"


def has_cuda(torch_module: object) -> bool:
    """Whether torch reports a CUDA device it can run on.

    Only availability is asked. Memory is never inspected, reserved or assumed, so a graphics
    device that is reported but cannot allocate still falls back to the processor instead of
    failing later.

    Args:
        torch_module: the imported torch module.

    Returns:
        True when torch reports a usable CUDA device.
    """
    cuda = getattr(torch_module, "cuda", None)
    is_available = getattr(cuda, "is_available", None)
    if not callable(is_available):
        return False

    try:
        return bool(is_available())
    except Exception:  # noqa: BLE001  a broken CUDA build falls back, never stops the model
        return False


def select_device(torch_module: object, requested: str = "auto") -> str:
    """The torch device an optional model runs on: CUDA when usable and allowed, else the processor.

    Args:
        torch_module: the imported torch module.
        requested: "auto" or "cuda" to allow the graphics device, "cpu" to stay on the processor.

    Returns:
        "cuda" or "cpu"; anything unrecognised stays on the processor.
    """
    if requested == CPU:
        return CPU

    if requested in ("auto", CUDA) and has_cuda(torch_module):
        return CUDA

    return CPU


def select_dtype(torch_module: object, device: str) -> object:
    """Half precision on the graphics device, full precision on the processor.

    Args:
        torch_module: the imported torch module.
        device: "cuda" or "cpu".

    Returns:
        torch.float16 for CUDA, torch.float32 otherwise.
    """
    if device == CUDA:
        return torch_module.float16

    return torch_module.float32
