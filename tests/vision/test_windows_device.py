from __future__ import annotations

import types

from runtime import pointermodel
from runtime.host.windows import device


class FakeCuda:
    def __init__(self, is_available: bool = False):
        self._is_available = is_available

    def is_available(self) -> bool:
        return self._is_available


class FakeModel:
    """A model that records where it was moved and refuses the graphics device."""

    def __init__(self, refusal: Exception | None = None):
        self._refusal = refusal
        self.moves: list[tuple[str, object]] = []

    def to(self, chosen_device: str, dtype: object = None) -> FakeModel:
        if self._refusal is not None and chosen_device != device.CPU:
            raise self._refusal

        self.moves.append((chosen_device, dtype))

        return self


def fake_torch(cuda_available: bool = False, mps_available: bool = False) -> types.SimpleNamespace:
    """A torch module with the pieces device selection reads, and no device behind them."""
    mps = types.SimpleNamespace(is_available=lambda: mps_available)

    return types.SimpleNamespace(cuda=FakeCuda(is_available=cuda_available),
                                 backends=types.SimpleNamespace(mps=mps), float16="half", float32="full")


def test_cuda_is_reported_when_torch_has_it() -> None:
    assert device.has_cuda(fake_torch(cuda_available=True)) is True


def test_cuda_is_not_reported_without_it() -> None:
    assert device.has_cuda(fake_torch()) is False


def test_cuda_is_not_reported_without_a_cuda_backend() -> None:
    assert device.has_cuda(types.SimpleNamespace(backends=types.SimpleNamespace())) is False


def test_metal_is_reported_when_torch_has_it() -> None:
    assert device.has_mps(fake_torch(mps_available=True)) is True


def test_metal_is_not_reported_without_it() -> None:
    assert device.has_mps(fake_torch()) is False


def test_auto_takes_the_metal_device_when_it_is_usable() -> None:
    assert device.select_device(fake_torch(cuda_available=True, mps_available=True)) == "mps"


def test_auto_takes_cuda_when_only_it_is_usable() -> None:
    assert device.select_device(fake_torch(cuda_available=True)) == "cuda"


def test_auto_falls_back_to_the_processor_with_no_graphics_device() -> None:
    assert device.select_device(fake_torch()) == "cpu"


def test_cuda_asked_for_is_taken_when_it_is_usable() -> None:
    assert device.select_device(fake_torch(cuda_available=True), "cuda") == "cuda"


def test_cuda_asked_for_falls_back_to_the_processor_without_it() -> None:
    assert device.select_device(fake_torch(), "cuda") == "cpu"


def test_metal_asked_for_falls_back_to_the_processor_without_it() -> None:
    assert device.select_device(fake_torch(), "mps") == "cpu"


def test_the_processor_is_kept_even_when_a_graphics_device_is_usable() -> None:
    torch_module = fake_torch(cuda_available=True, mps_available=True)

    assert device.select_device(torch_module, "cpu") == "cpu"


def test_an_unknown_device_falls_back_to_the_processor() -> None:
    assert device.select_device(fake_torch(cuda_available=True), "quantum") == "cpu"


def test_dtype_is_half_on_a_graphics_device_and_full_on_the_processor() -> None:
    torch_module = fake_torch()

    assert device.select_dtype(torch_module, "cuda") == "half"
    assert device.select_dtype(torch_module, "mps") == "half"
    assert device.select_dtype(torch_module, "cpu") == "full"


def test_the_pointer_model_takes_the_metal_device_when_it_is_usable() -> None:
    assert pointermodel.torch_placement(fake_torch(mps_available=True)) == ("mps", "half")


def test_the_pointer_model_takes_cuda_when_only_it_is_usable() -> None:
    assert pointermodel.torch_placement(fake_torch(cuda_available=True)) == ("cuda", "half")


def test_the_pointer_model_stays_on_the_processor_with_no_graphics_device() -> None:
    assert pointermodel.torch_placement(fake_torch()) == ("cpu", "full")


def test_a_model_stays_on_the_graphics_device_it_was_moved_to() -> None:
    model = FakeModel()

    assert pointermodel.place_on_device(fake_torch(), model, "cuda") == "cuda"
    assert model.moves == [("cuda", None)]


def test_a_graphics_device_that_cannot_allocate_falls_back_to_the_processor() -> None:
    model = FakeModel(refusal=RuntimeError("CUDA out of memory"))

    assert pointermodel.place_on_device(fake_torch(), model, "cuda") == "cpu"
    assert model.moves == [("cpu", "full")]


def test_a_model_asked_for_the_processor_never_leaves_it() -> None:
    model = FakeModel(refusal=RuntimeError("CUDA out of memory"))

    assert pointermodel.place_on_device(fake_torch(), model, "cpu") == "cpu"
    assert model.moves == [("cpu", None)]


def test_the_prefilter_takes_its_device_from_the_shared_selector() -> None:
    from action import torch_encoder

    assert torch_encoder.select_device is device.select_device
