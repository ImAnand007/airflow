from __future__ import annotations

import threading
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass

import pytest

from runtime.host import ocr_scale


@dataclass(frozen=True)
class FakeImage:
    width: int
    height: int


class QuartzFailure(Exception):
    pass


class FakeObjc:
    def autorelease_pool(self) -> AbstractContextManager[None]:
        return nullcontext()


@dataclass(frozen=True)
class FakeOutput:
    source: object


class FakeFilter:
    def __init__(self, source: object) -> None:
        self.source = source
        self.values: dict[str, object] = {}

    def setValue_forKey_(self, value: object, key: str) -> None:
        self.values[key] = value

    def outputImage(self) -> object:
        return FakeOutput(self.source)


class FakeFilterFactory:
    def __init__(self) -> None:
        self.names: list[str] = []

    def filterWithName_(self, name: str) -> FakeFilter:
        self.names.append(name)
        return FakeFilter(name)


class FakeImageAllocator:
    def initWithCGImage_(self, image: object) -> object:
        return FakeOutput(image)


class FakeCIImage:
    @staticmethod
    def alloc() -> FakeImageAllocator:
        return FakeImageAllocator()


class FakeCIContext:
    def __init__(self, create_context: Callable[[], object]) -> None:
        self._create_context = create_context

    def contextWithOptions_(self, options: object) -> object:
        return self._create_context()


class FakeQuartz:
    def __init__(self, create_context: Callable[[], object]) -> None:
        self.CIContext = FakeCIContext(create_context)
        self.CIImage = FakeCIImage
        self.CIFilter = FakeFilterFactory()
        self.size_failure: Exception | None = None

    def CGImageGetWidth(self, image: object) -> int:
        if self.size_failure is not None:
            raise self.size_failure

        return int(image.width)

    def CGImageGetHeight(self, image: object) -> int:
        if self.size_failure is not None:
            raise self.size_failure

        return int(image.height)

    def CGRectMake(self, x: float, y: float, width: float, height: float) -> tuple[float, float, float, float]:
        return x, y, width, height


class FakeContext:
    def __init__(self, failure: Exception | None = None, returns_none: bool = False) -> None:
        self.failure = failure
        self.returns_none = returns_none

    def createCGImage_fromRect_(self, output: object, rect: tuple[float, float, float, float]) -> object | None:
        if self.failure is not None:
            raise self.failure

        if self.returns_none:
            return None

        return FakeImage(int(rect[2]), int(rect[3]))


class FakeContextFactory:
    def __init__(self, factories: list[Callable[[], object]]) -> None:
        self._factories = factories
        self._lock = threading.Lock()
        self.attempts = 0

    def create(self) -> object:
        with self._lock:
            index = self.attempts
            self.attempts += 1

        factory = self._factories[min(index, len(self._factories) - 1)]
        return factory()


def scale_native(quartz: FakeQuartz, image: object,
                 graphics: ocr_scale._CoreImageGraphics | None = None) -> object:
    active = graphics if graphics is not None else ocr_scale._CoreImageGraphics(
        quartz=quartz, objc_module=FakeObjc())

    return ocr_scale.scale_for_text(image, [0.0, 0.0, 400.0, 300.0], graphics=active)


def test_the_native_adapter_scales_an_image_and_reuses_its_context() -> None:
    factory = FakeContextFactory([FakeContext])
    quartz = FakeQuartz(factory.create)
    graphics = ocr_scale._CoreImageGraphics(quartz=quartz, objc_module=FakeObjc())

    first = scale_native(quartz, FakeImage(400, 300), graphics)
    second = scale_native(quartz, FakeImage(400, 300), graphics)

    assert first == FakeImage(800, 600)
    assert second == FakeImage(800, 600)
    assert factory.attempts == 1


def test_native_context_creation_is_thread_safe() -> None:
    first_started = threading.Event()
    release_first = threading.Event()
    extra_started = threading.Event()
    attempts_lock = threading.Lock()
    attempts = 0

    def create_context() -> object:
        nonlocal attempts
        with attempts_lock:
            attempts += 1
            attempt = attempts

        if attempt == 1:
            first_started.set()
            release_first.wait(timeout=2.0)
        else:
            extra_started.set()

        return FakeContext()

    quartz = FakeQuartz(create_context)
    graphics = ocr_scale._CoreImageGraphics(quartz=quartz, objc_module=FakeObjc())
    scaled_images: list[object] = []

    def scale() -> None:
        scaled_images.append(scale_native(quartz, FakeImage(400, 300), graphics))

    first = threading.Thread(target=scale)
    first.start()
    assert first_started.wait(timeout=2.0)

    second_call_started = threading.Event()

    def scale_second() -> None:
        second_call_started.set()
        scale()

    second = threading.Thread(target=scale_second)
    second.start()
    assert second_call_started.wait(timeout=2.0)
    assert not extra_started.wait(timeout=0.05)

    release_first.set()
    first.join(timeout=2.0)
    second.join(timeout=2.0)

    assert not first.is_alive()
    assert not second.is_alive()
    assert attempts == 1
    assert scaled_images == [FakeImage(800, 600), FakeImage(800, 600)]


@pytest.mark.parametrize("placeholder", [None, object()])
def test_an_unusable_context_placeholder_is_not_cached(placeholder: object) -> None:
    factory = FakeContextFactory([lambda: placeholder, FakeContext])
    quartz = FakeQuartz(factory.create)
    graphics = ocr_scale._CoreImageGraphics(quartz=quartz, objc_module=FakeObjc())
    image = FakeImage(400, 300)

    first = scale_native(quartz, image, graphics)
    second = scale_native(quartz, image, graphics)

    assert first is image
    assert second == FakeImage(800, 600)
    assert factory.attempts == 2


def test_a_context_creation_error_is_retried_after_fallback() -> None:
    def fail_creation() -> object:
        raise QuartzFailure("Core Image context creation failed")

    factory = FakeContextFactory([fail_creation, FakeContext])
    quartz = FakeQuartz(factory.create)
    graphics = ocr_scale._CoreImageGraphics(quartz=quartz, objc_module=FakeObjc())
    image = FakeImage(400, 300)

    first = scale_native(quartz, image, graphics)
    second = scale_native(quartz, image, graphics)

    assert first is image
    assert second == FakeImage(800, 600)
    assert factory.attempts == 2


@pytest.mark.parametrize("failed_context", [
    lambda: FakeContext(failure=QuartzFailure("Core Image scaling failed")),
    lambda: FakeContext(returns_none=True),
])
def test_a_failed_context_is_replaced_on_the_next_call(failed_context: Callable[[], object]) -> None:
    factory = FakeContextFactory([failed_context, FakeContext])
    quartz = FakeQuartz(factory.create)
    graphics = ocr_scale._CoreImageGraphics(quartz=quartz, objc_module=FakeObjc())
    image = FakeImage(400, 300)

    first = scale_native(quartz, image, graphics)
    second = scale_native(quartz, image, graphics)

    assert first is image
    assert second == FakeImage(800, 600)
    assert factory.attempts == 2


def test_a_quartz_size_failure_leaves_the_image_unchanged() -> None:
    quartz = FakeQuartz(FakeContext)
    quartz.size_failure = QuartzFailure("Quartz size lookup failed")
    graphics = ocr_scale._CoreImageGraphics(quartz=quartz, objc_module=FakeObjc())
    image = FakeImage(400, 300)

    assert scale_native(quartz, image, graphics) is image
    assert quartz.CIFilter.names == []
