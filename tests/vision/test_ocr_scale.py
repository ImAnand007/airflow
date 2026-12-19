from __future__ import annotations

from dataclasses import dataclass

import pytest

from runtime.host import ocr_scale


@dataclass(frozen=True)
class FakeImage:
    width: int
    height: int


class FakeGraphics:
    def __init__(self, scaled_size: tuple[int, int] | None = None,
                 failure: Exception | None = None, returns_none: bool = False) -> None:
        self.scaled_size = scaled_size
        self.failure = failure
        self.returns_none = returns_none
        self.scale_calls: list[tuple[object, int, int]] = []

    def image_size(self, image: object) -> tuple[int, int] | None:
        if isinstance(image, FakeImage):
            return image.width, image.height

        return None

    def scale_image(self, image: object, width: int, height: int) -> object | None:
        self.scale_calls.append((image, width, height))
        if self.failure is not None:
            raise self.failure

        if self.returns_none:
            return None

        if self.scaled_size is not None:
            return FakeImage(*self.scaled_size)

        return FakeImage(width, height)


def test_a_one_x_window_image_is_upscaled_to_twice_its_point_size() -> None:
    image = FakeImage(400, 300)
    graphics = FakeGraphics()

    scaled = ocr_scale.scale_for_text(image, [10.0, 20.0, 400.0, 300.0], graphics=graphics)

    assert scaled == FakeImage(800, 600)
    assert graphics.scale_calls == [(image, 800, 600)]


@pytest.mark.parametrize(("size", "frame"), [
    ((800, 600), [0.0, 0.0, 400.0, 300.0]),
    ((600, 450), [0.0, 0.0, 400.0, 300.0]),
    ((400, 600), [0.0, 0.0, 400.0, 300.0]),
    ((400, 300), [0.0, 0.0, 400.5, 300.0]),
    ((800, 600), [0.0, 0.0, 400.5, 300.0]),
])
def test_two_x_mismatched_and_fractional_images_are_left_unchanged(
        size: tuple[int, int], frame: list[float]) -> None:
    image = FakeImage(*size)
    graphics = FakeGraphics()

    assert ocr_scale.scale_for_text(image, frame, graphics=graphics) is image
    assert graphics.scale_calls == []


@pytest.mark.parametrize("frame", [
    [0.0, 0.0, 0.0, 300.0],
    [0.0, 0.0, 400.0, -300.0],
    [0.0, 0.0, float("nan"), 300.0],
    [0.0, 0.0, 400.0, float("inf")],
    [0.0, 0.0, 400.0],
    [0.0, 0.0, 400.0, 300.0, 1.0],
])
def test_invalid_frames_are_left_unchanged(frame: list[float]) -> None:
    image = FakeImage(400, 300)
    graphics = FakeGraphics()

    assert ocr_scale.scale_for_text(image, frame, graphics=graphics) is image
    assert graphics.scale_calls == []


def test_a_missing_image_is_returned_as_is() -> None:
    graphics = FakeGraphics()

    assert ocr_scale.scale_for_text(None, [0.0, 0.0, 400.0, 300.0], graphics=graphics) is None
    assert graphics.scale_calls == []


def test_an_image_without_a_valid_size_is_left_unchanged() -> None:
    image = object()
    graphics = FakeGraphics()

    assert ocr_scale.scale_for_text(image, [0.0, 0.0, 400.0, 300.0], graphics=graphics) is image
    assert graphics.scale_calls == []


def test_a_2560_by_1440_image_is_scaled() -> None:
    image = FakeImage(2560, 1440)
    graphics = FakeGraphics()

    assert ocr_scale.scale_for_text(image, [0.0, 0.0, 2560.0, 1440.0], graphics=graphics) == FakeImage(5120, 2880)


def test_an_image_at_the_pixel_limit_is_scaled() -> None:
    image = FakeImage(2000, 2000)
    graphics = FakeGraphics()

    assert ocr_scale.scale_for_text(image, [0.0, 0.0, 2000.0, 2000.0], graphics=graphics) == FakeImage(4000, 4000)


def test_an_image_above_the_pixel_limit_is_left_unchanged() -> None:
    image = FakeImage(2000, 2001)
    graphics = FakeGraphics()

    assert ocr_scale.scale_for_text(image, [0.0, 0.0, 2000.0, 2001.0], graphics=graphics) is image
    assert graphics.scale_calls == []


def test_an_image_above_the_pixel_limit_with_a_short_edge_is_left_unchanged() -> None:
    image = FakeImage(2560, 1563)
    graphics = FakeGraphics()

    assert ocr_scale.scale_for_text(image, [0.0, 0.0, 2560.0, 1563.0], graphics=graphics) is image
    assert graphics.scale_calls == []


def test_an_image_at_the_edge_limit_is_scaled() -> None:
    image = FakeImage(2560, 1)
    graphics = FakeGraphics()

    assert ocr_scale.scale_for_text(image, [0.0, 0.0, 2560.0, 1.0], graphics=graphics) == FakeImage(5120, 2)


def test_an_image_above_the_edge_limit_is_left_unchanged() -> None:
    image = FakeImage(2561, 1)
    graphics = FakeGraphics()

    assert ocr_scale.scale_for_text(image, [0.0, 0.0, 2561.0, 1.0], graphics=graphics) is image
    assert graphics.scale_calls == []


def test_a_missing_scaled_image_falls_back_to_the_original() -> None:
    image = FakeImage(400, 300)
    graphics = FakeGraphics(returns_none=True)

    assert ocr_scale.scale_for_text(image, [0.0, 0.0, 400.0, 300.0], graphics=graphics) is image
    assert graphics.scale_calls == [(image, 800, 600)]


def test_a_missized_scaled_image_falls_back_to_the_original() -> None:
    image = FakeImage(400, 300)
    graphics = FakeGraphics(scaled_size=(800, 601))

    assert ocr_scale.scale_for_text(image, [0.0, 0.0, 400.0, 300.0], graphics=graphics) is image
    assert graphics.scale_calls == [(image, 800, 600)]


def test_a_scaling_failure_falls_back_to_the_original() -> None:
    image = FakeImage(400, 300)
    graphics = FakeGraphics(failure=RuntimeError("Core Image unavailable"))

    assert ocr_scale.scale_for_text(image, [0.0, 0.0, 400.0, 300.0], graphics=graphics) is image
    assert graphics.scale_calls == [(image, 800, 600)]


def test_an_unexpected_scaling_failure_falls_back_to_the_original() -> None:
    image = FakeImage(400, 300)
    graphics = FakeGraphics(failure=LookupError("unexpected Quartz failure"))

    assert ocr_scale.scale_for_text(image, [0.0, 0.0, 400.0, 300.0], graphics=graphics) is image
    assert graphics.scale_calls == [(image, 800, 600)]
