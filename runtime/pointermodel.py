from __future__ import annotations

import importlib.util
import math
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from . import capacity
from .coordinates import DEFAULT_GRID, _is_number
from .host.windows.device import CPU, select_device, select_dtype

POINTER_MODULES = ("torch", "transformers", "torchvision")
# A pointer model with no entry in the `pointers` map of data/fast.yaml is asked the way Holo is.
HOLO_MODEL = "Hcompany/Holo-3.1-0.8B"
# The question and grid Holo was measured with, for a profile map that leaves its entry out.
HOLO_PROFILE = {"prompt": ('Localize an element on the GUI image according to the provided target and output a click '
                           'position. You must output a valid JSON following the format: {"x": int, "y": int}. '
                           'Your target is: {target}'),
                "grid": DEFAULT_GRID}


@dataclass(frozen=True)
class PointerSelection:
    model: dict[str, object] | None
    is_substituted: bool = False
    is_missing: bool = False


def pointing_enabled(policy: capacity.Settings | None, report_disabled: Callable[[], None]) -> bool:
    """Whether this Mac's memory allows the local pointer model to run."""
    if (policy or capacity.settings()).pointer:
        return True

    report_disabled()

    return False


def dependencies_present(find_spec: Callable[[str], object | None] = importlib.util.find_spec) -> bool:
    """Whether the local pointer model can run: a torch model through transformers, whose processor
    loads a video processor from torchvision even for a picture on its own."""
    return all(find_spec(module) is not None for module in POINTER_MODULES)


def pointer_for(name: str, load: Callable[[str], dict[str, object]]) -> PointerSelection:
    """The pointer model to load: the configured one when it is on this Mac, else Holo when it is.

    Nothing is downloaded here; setup_models.sh fetches the configured one.
    """
    loaded = pointer_on_this_mac(name, load)
    if loaded is not None:
        return PointerSelection(loaded)

    if name == HOLO_MODEL:
        return PointerSelection(None, is_missing=True)

    loaded = pointer_on_this_mac(HOLO_MODEL, load)
    if loaded is None:
        return PointerSelection(None, is_missing=True)

    return PointerSelection(loaded, is_substituted=True)


def pointer_on_this_mac(name: str, load: Callable[[str], dict[str, object]]) -> dict[str, object] | None:
    """The pointer model loaded from this Mac, None when it is not here or will not load."""
    try:
        return load(name)
    except (OSError, ValueError):
        return None


def torch_placement(torch_module: object) -> tuple[str, object]:
    """The device and the floating point type the pointer model runs on for this machine.

    Args:
        torch_module: the imported torch module.

    Returns:
        The device name and the dtype to load the model with.
    """
    device = select_device(torch_module)

    return device, select_dtype(torch_module, device)


def place_on_device(torch_module: object, model: object, device: str) -> str:
    """Move `model` onto `device`, keeping it on the processor when torch cannot allocate there.

    Args:
        torch_module: the imported torch module.
        model: the loaded model, on the processor.
        device: the device the model was asked for.

    Returns:
        The device the model ended up on.
    """
    try:
        model.to(device)
    except RuntimeError:
        model.to(CPU, dtype=select_dtype(torch_module, CPU))

        return CPU

    return device


def load_pointer(name: str) -> dict[str, object]:
    """The pointer model, its processor and torch, loaded from this machine through transformers.

    Both loads are local only: a model that is not here is never fetched over the network.
    """
    import torch
    from transformers import AutoModelForImageTextToText, AutoProcessor
    device, dtype = torch_placement(torch)
    processor = AutoProcessor.from_pretrained(name, local_files_only=True)
    model = AutoModelForImageTextToText.from_pretrained(name, dtype=dtype, local_files_only=True).eval()
    device = place_on_device(torch, model, device)

    return {"name": name, "processor": processor, "model": model, "device": device, "torch": torch}


def ask_without_thinking(processor: object) -> dict[str, bool]:
    """`enable_thinking` off, for the models whose chat template reads the flag.

    transformers hands an argument its model's template does not read to the processor's own call,
    and warns about it on every call: only the models that read the flag are told.
    """
    template = processor.chat_template
    if isinstance(template, dict):
        template = template.get("default")
    if "enable_thinking" not in (template or ""):
        return {}

    return {"enable_thinking": False}


def pointer_profile(model_id: str, configuration: Mapping[str, object],
                    report_grid_ignored: Callable[[object], None]) -> tuple[str, tuple[float, float]]:
    """The question template and answer grid a pointer model was measured with (data/fast.yaml).

    A model with no entry there is asked the way Holo is, with the question and grid kept here
    when the map has no entry for Holo either.
    """
    pointers = configuration.get("pointers") or {}
    chosen = pointers.get(model_id)
    if chosen is None:
        chosen = pointers.get(HOLO_MODEL, HOLO_PROFILE)

    return chosen["prompt"], answer_grid(chosen.get("grid"), report_grid_ignored)


def answer_grid(configured: object, report_grid_ignored: Callable[[object], None]) -> tuple[float, float]:
    """The grid a model's answer is on: two finite positive numbers, else 1000 by 1000, said once."""
    if is_grid(configured):
        return float(configured[0]), float(configured[1])

    report_grid_ignored(configured)

    return DEFAULT_GRID


def is_grid(configured: object) -> bool:
    """Whether this is two finite positive numbers, for the width and the height."""
    if not isinstance(configured, (list, tuple)) or len(configured) != 2:
        return False

    return all(_is_number(size) and math.isfinite(size) and size > 0 for size in configured)


def report_unavailable() -> None:
    """Say on the error stream why pointing at an icon does nothing on this Mac."""
    print("vision: pointing at an icon needs torch, transformers and torchvision, which are not "
          "installed; the window's text is still read by the system", file=sys.stderr)


def report_disabled() -> None:
    """Say on the error stream that this Mac's memory keeps the pointer model off."""
    print("vision: this Mac's memory keeps the local pointer model off (runtime/capacity.py); "
          "the window's text is still read by the system", file=sys.stderr)


def report_substituted(name: str) -> None:
    """Say on the error stream that the configured pointer is not here and Holo is."""
    print(f"vision: {name} is not on this Mac; pointing with {HOLO_MODEL}, which is", file=sys.stderr)


def report_missing(name: str) -> None:
    """Say on the error stream that neither the configured pointer nor Holo is here."""
    print(f"vision: neither {name} nor {HOLO_MODEL} is on this Mac; pointing at an icon is "
          "unavailable until tools/scripts/setup_models.sh fetches the configured one",
          file=sys.stderr)


def report_grid_ignored(configured: object) -> None:
    """Say on the error stream that the configured grid cannot be read on."""
    print(f"vision: the grid {configured!r} is not two positive numbers; answers are read on "
          f"{DEFAULT_GRID[0]:g} by {DEFAULT_GRID[1]:g}", file=sys.stderr)
