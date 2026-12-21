from __future__ import annotations

import subprocess
import sys
import types
from pathlib import Path

import pytest

from runtime.host.windows import device

ROOT = Path(__file__).resolve().parent.parent.parent


class FakeCuda:
    def __init__(self, is_available: bool = False, error: Exception | None = None):
        self._is_available = is_available
        self._error = error

    def is_available(self) -> bool:
        if self._error is not None:
            raise self._error

        return self._is_available


def fake_torch(cuda: object | None = None, mps_available: bool = False) -> types.SimpleNamespace:
    """A torch module with the pieces device selection reads, and no device behind them."""
    mps = types.SimpleNamespace(is_available=lambda: mps_available)

    return types.SimpleNamespace(cuda=cuda, backends=types.SimpleNamespace(mps=mps),
                                 float16="half", float32="full")


def test_cuda_is_reported_when_torch_has_it() -> None:
    assert device.has_cuda(fake_torch(cuda=FakeCuda(is_available=True))) is True


def test_cuda_is_not_reported_without_a_cuda_attribute() -> None:
    assert device.has_cuda(fake_torch()) is False


def test_a_cuda_check_that_raises_is_not_usable() -> None:
    broken = FakeCuda(error=RuntimeError("no driver"))

    assert device.has_cuda(fake_torch(cuda=broken)) is False


def test_auto_uses_cuda_when_it_is_usable() -> None:
    assert device.select_device(fake_torch(cuda=FakeCuda(is_available=True))) == "cuda"


def test_auto_falls_back_to_the_processor_without_cuda() -> None:
    assert device.select_device(fake_torch()) == "cpu"


def test_cpu_is_kept_even_when_cuda_is_usable() -> None:
    torch_module = fake_torch(cuda=FakeCuda(is_available=True))

    assert device.select_device(torch_module, "cpu") == "cpu"


def test_cuda_requested_without_cuda_falls_back_to_the_processor() -> None:
    assert device.select_device(fake_torch(), "cuda") == "cpu"


def test_an_unknown_device_falls_back_to_the_processor() -> None:
    torch_module = fake_torch(cuda=FakeCuda(is_available=True))

    assert device.select_device(torch_module, "quantum") == "cpu"


def test_dtype_is_half_on_cuda_and_full_on_the_processor() -> None:
    torch_module = fake_torch()

    assert device.select_dtype(torch_module, "cuda") == "half"
    assert device.select_dtype(torch_module, "cpu") == "full"


def test_the_pointer_model_uses_cuda_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    from runtime import pointermodel
    monkeypatch.setattr(sys, "platform", "win32")

    placement = pointermodel.torch_placement(fake_torch(cuda=FakeCuda(is_available=True)))

    assert placement == ("cuda", "half")


def test_the_pointer_model_falls_back_to_the_processor_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    from runtime import pointermodel
    monkeypatch.setattr(sys, "platform", "win32")

    placement = pointermodel.torch_placement(fake_torch())

    assert placement == ("cpu", "full")


def test_the_pointer_model_keeps_the_mac_graphics_processor(monkeypatch: pytest.MonkeyPatch) -> None:
    from runtime import pointermodel
    monkeypatch.setattr(sys, "platform", "darwin")

    placement = pointermodel.torch_placement(fake_torch(mps_available=True))

    assert placement == ("mps", "half")


def test_the_pointer_model_keeps_the_mac_processor_without_mps(monkeypatch: pytest.MonkeyPatch) -> None:
    from runtime import pointermodel
    monkeypatch.setattr(sys, "platform", "darwin")

    placement = pointermodel.torch_placement(fake_torch(mps_available=False))

    assert placement == ("cpu", "full")


def test_the_prefilter_uses_cuda_on_windows_when_it_is_usable(monkeypatch: pytest.MonkeyPatch) -> None:
    from action.torch_encoder import _available_device
    monkeypatch.setattr(sys, "platform", "win32")

    assert _available_device(fake_torch(cuda=FakeCuda(is_available=True)), "cuda") == "cuda"


def test_the_prefilter_falls_back_to_the_processor_when_cuda_is_unusable(monkeypatch: pytest.MonkeyPatch) -> None:
    from action.torch_encoder import _available_device
    monkeypatch.setattr(sys, "platform", "win32")

    assert _available_device(fake_torch(), "cuda") == "cpu"


def test_the_prefilter_keeps_the_mac_graphics_processor(monkeypatch: pytest.MonkeyPatch) -> None:
    from action.torch_encoder import _available_device
    monkeypatch.setattr(sys, "platform", "darwin")

    assert _available_device(fake_torch(mps_available=True), "mps") == "mps"
    assert _available_device(fake_torch(mps_available=False), "mps") == "cpu"


def test_the_prefilter_keeps_the_processor_when_it_is_asked_for() -> None:
    from action.torch_encoder import _available_device

    assert _available_device(fake_torch(cuda=FakeCuda(is_available=True)), "cpu") == "cpu"


def test_the_windows_device_module_imports_no_torch() -> None:
    check = (
        "import importlib, sys\n"
        "importlib.import_module('runtime.host.windows.device')\n"
        "raise SystemExit(1 if 'torch' in sys.modules else 0)\n"
    )
    result = subprocess.run([sys.executable, "-c", check], cwd=ROOT, capture_output=True, text=True)

    assert result.returncode == 0, result.stdout + result.stderr
