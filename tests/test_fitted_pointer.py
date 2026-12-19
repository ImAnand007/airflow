from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from runtime import host, pixels, pointerimage, vision
from runtime.axtree import Snapshot
from runtime.host import pointer

Size = tuple[int, int]


class FakePicture:
    def __init__(self, size: Size, mode: str = "RGB") -> None:
        self.size = size
        self.mode = mode
        self.resize_calls: list[Size] = []
        self.convert_calls: list[str] = []

    def resize(self, size: Size) -> FakePicture:
        self.resize_calls.append(size)
        return FakePicture(size)

    def convert(self, mode: str) -> FakePicture:
        self.convert_calls.append(mode)
        return FakePicture(self.size, mode)


class FakePixels:
    def __init__(self, fitted: object | None = None, points: object | None = None,
                 fitted_error: Exception | None = None) -> None:
        self.fitted = fitted
        self.points = points
        self.fitted_error = fitted_error
        self.fitted_calls: list[tuple[object, list[float], Size]] = []
        self.points_calls: list[tuple[object, list[float], Size]] = []

    def pointer_fitted_picture(self, image: object, frame: list[float], size: Size) -> object | None:
        self.fitted_calls.append((image, frame, size))
        if self.fitted_error is not None:
            raise self.fitted_error

        return self.fitted

    def pointer_picture(self, image: object, frame: list[float], size: Size) -> object | None:
        self.points_calls.append((image, frame, size))
        return self.points


@contextmanager
def scoped_host(fake: object) -> Iterator[object]:
    host.set_host(fake)
    try:
        yield fake
    finally:
        host.set_host(None)


def point_at_with(fake_pixels: FakePixels, image: object, frame: list[float],
                  seen: list[object], prepare=None) -> object | None:
    options = {"prepare": prepare} if prepare is not None else {}
    with scoped_host(SimpleNamespace(pixels=fake_pixels)):
        return vision.point_at(
            Snapshot(app={"pid": 7}, elements=[]), None, "toca el tacho",
            grab=lambda pid: (image, frame),
            locate=lambda picture, target: seen.append(picture) or ((10.0, 10.0), (100.0, 100.0)),
            nameless=lambda *args: True, allowed=lambda: True, **options,
        )


def test_point_at_draws_an_opaque_window_directly_at_the_fitted_pointer_size() -> None:
    image = object()
    frame = [100.0, 50.0, 1512.0, 982.0]
    fitted = FakePicture((1024, 665))
    fake_pixels = FakePixels(fitted=fitted)

    with scoped_host(SimpleNamespace(pixels=fake_pixels)):
        element = vision.point_at(
            Snapshot(app={"pid": 7}, elements=[]), object(), "toca el tacho",
            grab=lambda pid: (image, frame),
            locate=lambda picture, target: ((512.0, 332.5), (1024.0, 665.0)),
            nameless=lambda *args: True, allowed=lambda: True,
        )

    assert fake_pixels.fitted_calls == [(image, frame, (1024, 665))]
    assert fake_pixels.points_calls == []
    assert element is not None
    assert element.frame == [round(100 + 512 / 1024 * 1512 - 12, 1),
                             round(50 + 332.5 / 665 * 982 - 12, 1), 24.0, 24.0]


def test_point_at_falls_back_to_point_size_for_a_fractional_window_frame() -> None:
    image = object()
    frame = [100.0, 50.0, 1512.5, 982.0]
    points = FakePicture((1512, 982))
    fake_pixels = FakePixels(fitted=FakePicture((1024, 665)), points=points)
    seen: list[object] = []

    element = point_at_with(fake_pixels, image, frame, seen)

    assert fake_pixels.fitted_calls == []
    assert fake_pixels.points_calls == [(image, frame, (1512, 982))]
    assert seen == [points]
    assert element is not None


@pytest.mark.parametrize("fitted", [None, FakePicture((1200, 700))])
def test_point_at_falls_back_when_the_direct_result_is_missing_or_mis_sized(
    fitted: object | None
) -> None:
    image = object()
    frame = [100.0, 50.0, 1512.0, 982.0]
    points = FakePicture((1512, 982))
    fake_pixels = FakePixels(fitted=fitted, points=points)
    seen: list[object] = []

    element = point_at_with(fake_pixels, image, frame, seen)

    assert fake_pixels.fitted_calls == [(image, frame, (1024, 665))]
    assert fake_pixels.points_calls == [(image, frame, (1512, 982))]
    assert seen == [points]
    assert element is not None


def test_point_at_keeps_an_in_memory_picture_on_the_point_sized_path() -> None:
    image = FakePicture((2400, 1400))
    frame = [100.0, 50.0, 1200.0, 700.0]
    fake_pixels = FakePixels(fitted=FakePicture((1024, 597)))
    seen: list[object] = []

    element = point_at_with(fake_pixels, image, frame, seen)

    assert fake_pixels.fitted_calls == []
    assert fake_pixels.points_calls == []
    assert len(seen) == 1 and seen[0].size == (1200, 700)
    assert element is not None


def test_point_at_preserves_an_injected_prepare_callable() -> None:
    prepared = FakePicture((1200, 700))
    fake_pixels = FakePixels(fitted=FakePicture((1024, 597)))
    seen: list[object] = []

    element = point_at_with(fake_pixels, object(), [100.0, 50.0, 1200.0, 700.0], seen,
                            prepare=lambda image, frame: prepared)

    assert seen == [prepared]
    assert fake_pixels.fitted_calls == []
    assert element is not None


def test_point_at_does_not_draw_for_a_scoped_snapshot() -> None:
    fake_pixels = FakePixels(fitted=FakePicture((1024, 665)))

    with scoped_host(SimpleNamespace(pixels=fake_pixels)):
        element = vision.point_at(
            Snapshot(app={"pid": 7}, elements=[], scope="sheet"), None, "toca el tacho",
            grab=lambda pid: (object(), [100.0, 50.0, 1512.0, 982.0]),
            locate=lambda *args: ((10.0, 10.0), (100.0, 100.0)),
            nameless=lambda *args: True, allowed=lambda: True,
        )

    assert element is None
    assert fake_pixels.fitted_calls == []


def test_graphics_fitted_picture_fails_closed_without_a_supporting_host() -> None:
    with scoped_host(object()):
        found = pointerimage.graphics_fitted_picture(object(), [0.0, 0.0, 4.0, 2.0], (4, 2))
    with scoped_host(SimpleNamespace(pixels=FakePixels(fitted_error=RuntimeError("failed")))):
        failed = pointerimage.graphics_fitted_picture(object(), [0.0, 0.0, 4.0, 2.0], (4, 2))

    assert found is None
    assert failed is None


class FakeFittedGraphics:
    def __init__(self, picture: object | None = None, error: Exception | None = None) -> None:
        self.picture = picture
        self.error = error
        self.calls: list[tuple[object, list[float], Size]] = []

    def fitted_window_picture(self, image: object, frame: list[float], size: Size) -> object | None:
        self.calls.append((image, frame, size))
        if self.error is not None:
            raise self.error

        return self.picture


def test_pointer_fitted_picture_draws_through_injected_graphics_and_converts_to_rgb() -> None:
    picture = FakePicture((4, 2), mode="RGBA")
    graphics = FakeFittedGraphics(picture=picture)

    found = pointer.PictureBuilder(graphics).pointer_fitted_picture(
        "source", [0.0, 0.0, 4.0, 2.0], (4, 2)
    )

    assert graphics.calls == [("source", [0.0, 0.0, 4.0, 2.0], (4, 2))]
    assert picture.convert_calls == ["RGB"]
    assert found is not None and found.mode == "RGB"


@pytest.mark.parametrize("graphics", [
    FakeFittedGraphics(error=AttributeError("missing")),
    FakeFittedGraphics(error=RuntimeError("failed")),
    FakeFittedGraphics(picture=None),
])
def test_pointer_fitted_picture_fails_closed_when_drawing_fails(graphics: FakeFittedGraphics) -> None:
    assert pointer.PictureBuilder(graphics).pointer_fitted_picture(
        "source", [0.0, 0.0, 4.0, 2.0], (4, 2)
    ) is None


class FakeGraphics:
    kCGImageAlphaNoneSkipFirst = 1
    kCGBitmapByteOrder32Little = 2
    kCGInterpolationHigh = 3

    def __init__(self, source_size: Size, output_size: Size) -> None:
        self.source_size = source_size
        self.output_size = output_size
        self.calls: list[tuple[str, object]] = []

    def CGImageGetWidth(self, image: object) -> int:
        return self.output_size[0] if image == "scaled" else self.source_size[0]

    def CGImageGetHeight(self, image: object) -> int:
        return self.output_size[1] if image == "scaled" else self.source_size[1]

    def CGImageGetBytesPerRow(self, image: object) -> int:
        return self.output_size[0] * 4

    def CGColorSpaceCreateDeviceRGB(self) -> object:
        return "space"

    def CGBitmapContextCreate(self, data: object, width: int, height: int, bits: int,
                              bytes_per_row: int, space: object, info: int) -> object:
        self.calls.append(("context", (width, height, bits, bytes_per_row, info)))
        return "context"

    def CGContextSetInterpolationQuality(self, context: object, quality: object) -> None:
        self.calls.append(("quality", quality))

    def CGContextDrawImage(self, context: object, rect: object, image: object) -> None:
        self.calls.append(("draw", rect))

    def CGRectMake(self, x: float, y: float, width: float, height: float) -> tuple[float, float, float, float]:
        return x, y, width, height

    def CGBitmapContextCreateImage(self, context: object) -> object:
        return "scaled"

    def CGImageGetDataProvider(self, image: object) -> object:
        return "provider"

    def CGDataProviderCopyData(self, provider: object) -> bytes:
        return bytes(self.output_size[0] * self.output_size[1] * 4)


def test_fitted_window_picture_draws_the_whole_window_at_the_final_size() -> None:
    graphics = FakeGraphics(source_size=(8, 4), output_size=(2, 1))

    picture = pixels.fitted_window_picture("source", [0.0, 0.0, 4.0, 2.0], (2, 1), graphics=graphics)

    assert picture is not None and picture.size == (2, 1)
    assert ("context", (2, 1, 8, 8, 3)) in graphics.calls
    assert ("quality", FakeGraphics.kCGInterpolationHigh) in graphics.calls
    assert ("draw", (0, 0, 2, 1)) in graphics.calls


@pytest.mark.parametrize(("frame", "source_size"), [
    ([0.0, 0.0, 4.5, 2.0], (9, 4)),
    ([0.0, 0.0, 4.0, 2.0], (9, 4)),
    ([0.0, 0.0, 4.0, 2.0], (8, 5)),
    ([0.0, 0.0, 4.0, 2.0], (6, 3)),
    ([0.0, 0.0, 4.0, 2.0], (10, 5)),
])
def test_fitted_window_picture_rejects_fractional_frames_and_unexpected_backing(
    frame: list[float], source_size: Size
) -> None:
    graphics = FakeGraphics(source_size=source_size, output_size=(4, 2))

    found = pixels.fitted_window_picture("source", frame, (4, 2), graphics=graphics)

    assert found is None
    assert graphics.calls == []


def test_draw_window_picture_rejects_an_empty_target_size() -> None:
    graphics = FakeGraphics(source_size=(8, 4), output_size=(2, 1))

    with pytest.raises(ValueError):
        pixels.draw_window_picture("source", (0, 1), graphics=graphics)
