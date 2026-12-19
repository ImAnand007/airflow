from __future__ import annotations

from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass

import pytest

from runtime.host import ocr_scale


@dataclass(frozen=True)
class FakeImage:
    width: int
    height: int


@dataclass(frozen=True)
class FakePoint:
    x: float
    y: float


@dataclass(frozen=True)
class FakeSize:
    width: float
    height: float


@dataclass(frozen=True)
class FakeRect:
    x: float
    y: float
    width: float
    height: float

    @property
    def origin(self) -> FakePoint:
        return FakePoint(self.x, self.y)

    @property
    def size(self) -> FakeSize:
        return FakeSize(self.width, self.height)


class QuartzFailure(Exception):
    pass


class FakeObjc:
    def autorelease_pool(self) -> AbstractContextManager[None]:
        return nullcontext()


class FakeSource:
    def __init__(self, image: object) -> None:
        self.image = image


class FakeCIImage:
    def __init__(self, extent: FakeRect, cropped_image: object | None = None,
                 crop_failure: Exception | None = None, returns_none: bool = False) -> None:
        self._extent = extent
        self._cropped_image = cropped_image
        self._crop_failure = crop_failure
        self._returns_none = returns_none
        self.crop_rects: list[FakeRect] = []

    def extent(self) -> FakeRect:
        return self._extent

    def imageByCroppingToRect_(self, rect: FakeRect) -> object | None:
        self.crop_rects.append(rect)
        if self._crop_failure is not None:
            raise self._crop_failure

        if self._returns_none:
            return None

        if self._cropped_image is not None:
            return self._cropped_image

        return FakeCIImage(FakeRect(0.0, 0.0, rect.width, rect.height))


class FakeFilter:
    def __init__(self, output: object | None) -> None:
        self._output = output
        self.values: dict[str, object] = {}

    def setValue_forKey_(self, value: object, key: str) -> None:
        self.values[key] = value

    def outputImage(self) -> object | None:
        return self._output


class FakeFilterFactory:
    def __init__(self, output: object | None, returns_none: bool = False) -> None:
        self._output = output
        self._returns_none = returns_none
        self.names: list[str] = []
        self.filters: list[FakeFilter] = []

    def filterWithName_(self, name: str) -> FakeFilter | None:
        self.names.append(name)
        if self._returns_none:
            return None

        lanczos = FakeFilter(self._output)
        self.filters.append(lanczos)
        return lanczos


class FakeImageAllocator:
    def __init__(self, source: object | None) -> None:
        self._source = source
        self.images: list[object] = []

    def initWithCGImage_(self, image: object) -> object | None:
        self.images.append(image)
        return self._source


class FakeCIImageFactory:
    def __init__(self, source: object | None) -> None:
        self._source = source
        self.allocators: list[FakeImageAllocator] = []

    def alloc(self) -> FakeImageAllocator:
        allocator = FakeImageAllocator(self._source)
        self.allocators.append(allocator)
        return allocator


_DEFAULT_SOURCE = object()


class FakeQuartz:
    def __init__(self, output: object | None = None, source: object = _DEFAULT_SOURCE,
                 filter_returns_none: bool = False) -> None:
        selected_source = FakeSource(object()) if source is _DEFAULT_SOURCE else source
        self.CIImage = FakeCIImageFactory(selected_source)
        self.CIFilter = FakeFilterFactory(output, filter_returns_none)
        self.size_failure: Exception | None = None

    def CGImageGetWidth(self, image: object) -> int:
        if self.size_failure is not None:
            raise self.size_failure

        return int(image.width)

    def CGImageGetHeight(self, image: object) -> int:
        if self.size_failure is not None:
            raise self.size_failure

        return int(image.height)

    def CGRectMake(self, x: float, y: float, width: float, height: float) -> FakeRect:
        return FakeRect(x, y, width, height)


def scale_native(quartz: FakeQuartz, image: object) -> object:
    graphics = ocr_scale._CoreImageGraphics(quartz=quartz, objc_module=FakeObjc())

    return ocr_scale.scale_for_text(image, [0.0, 0.0, 400.0, 300.0], graphics=graphics)


def test_the_native_adapter_returns_a_cropped_scaled_ci_image_wrapper() -> None:
    output = FakeCIImage(FakeRect(0.0, 0.0, 800.0, 600.0))
    quartz = FakeQuartz(output)
    image = FakeImage(400, 300)

    scaled = scale_native(quartz, image)

    assert isinstance(scaled, ocr_scale.ScaledImage)
    assert (scaled.width, scaled.height) == (800, 600)
    assert scaled.ci_image.extent() == FakeRect(0.0, 0.0, 800.0, 600.0)
    assert output.crop_rects == [FakeRect(0.0, 0.0, 800.0, 600.0)]
    assert quartz.CIImage.allocators[0].images == [image]


def test_the_native_adapter_scales_with_lanczos_at_twice_size_and_identity_aspect_ratio() -> None:
    source = FakeSource("source")
    output = FakeCIImage(FakeRect(0.0, 0.0, 800.0, 600.0))
    quartz = FakeQuartz(output, source=source)

    scale_native(quartz, FakeImage(400, 300))

    assert quartz.CIFilter.names == [ocr_scale.LANCZOS_FILTER_NAME]
    assert quartz.CIFilter.filters[0].values == {
        ocr_scale.INPUT_IMAGE_KEY: source,
        ocr_scale.INPUT_SCALE_KEY: 2.0,
        ocr_scale.INPUT_ASPECT_RATIO_KEY: 1.0,
    }


def test_a_scaled_image_wrapper_reports_its_target_size_without_platform_calls() -> None:
    graphics = ocr_scale._CoreImageGraphics(quartz=object(), objc_module=FakeObjc())
    wrapped = ocr_scale.ScaledImage(object(), 800, 600)

    assert graphics.image_size(wrapped) == (800, 600)


def test_a_missing_ci_image_source_leaves_the_image_unchanged() -> None:
    quartz = FakeQuartz(FakeCIImage(FakeRect(0.0, 0.0, 800.0, 600.0)), source=None)
    image = FakeImage(400, 300)

    assert scale_native(quartz, image) is image
    assert quartz.CIFilter.names == []


def test_a_missing_lanczos_filter_leaves_the_image_unchanged() -> None:
    quartz = FakeQuartz(filter_returns_none=True)
    image = FakeImage(400, 300)

    assert scale_native(quartz, image) is image
    assert quartz.CIFilter.names == [ocr_scale.LANCZOS_FILTER_NAME]


def test_a_missing_filter_output_leaves_the_image_unchanged() -> None:
    quartz = FakeQuartz(None)
    image = FakeImage(400, 300)

    assert scale_native(quartz, image) is image
    assert len(quartz.CIFilter.filters) == 1


def test_a_missing_cropped_image_leaves_the_image_unchanged() -> None:
    output = FakeCIImage(FakeRect(0.0, 0.0, 800.0, 600.0), returns_none=True)
    quartz = FakeQuartz(output)
    image = FakeImage(400, 300)

    assert scale_native(quartz, image) is image
    assert output.crop_rects == [FakeRect(0.0, 0.0, 800.0, 600.0)]


def test_a_crop_failure_leaves_the_image_unchanged() -> None:
    output = FakeCIImage(FakeRect(0.0, 0.0, 800.0, 600.0), crop_failure=QuartzFailure("crop failed"))
    quartz = FakeQuartz(output)
    image = FakeImage(400, 300)

    assert scale_native(quartz, image) is image
    assert output.crop_rects == [FakeRect(0.0, 0.0, 800.0, 600.0)]


@pytest.mark.parametrize("extent", [
    FakeRect(0.0, 0.0, 800.0, 601.0),
    FakeRect(0.0, 0.0, 799.0, 600.0),
    FakeRect(1.0, 0.0, 800.0, 600.0),
    FakeRect(0.0, 1.0, 800.0, 600.0),
])
def test_a_cropped_image_with_the_wrong_extent_leaves_the_image_unchanged(extent: FakeRect) -> None:
    cropped = FakeCIImage(extent)
    output = FakeCIImage(FakeRect(0.0, 0.0, 800.0, 600.0), cropped_image=cropped)
    quartz = FakeQuartz(output)
    image = FakeImage(400, 300)

    assert scale_native(quartz, image) is image


def test_a_cropped_image_with_a_rounding_extent_stays_scaled() -> None:
    cropped = FakeCIImage(FakeRect(0.0, 0.0, 800.0000001, 600.0))
    output = FakeCIImage(FakeRect(0.0, 0.0, 800.0, 600.0), cropped_image=cropped)
    quartz = FakeQuartz(output)
    image = FakeImage(400, 300)

    assert scale_native(quartz, image) == ocr_scale.ScaledImage(cropped, 800, 600)


def test_a_quartz_size_failure_leaves_the_image_unchanged() -> None:
    quartz = FakeQuartz(FakeCIImage(FakeRect(0.0, 0.0, 800.0, 600.0)))
    quartz.size_failure = QuartzFailure("Quartz size lookup failed")
    image = FakeImage(400, 300)

    assert scale_native(quartz, image) is image
    assert quartz.CIFilter.names == []
    assert quartz.CIImage.allocators == []
