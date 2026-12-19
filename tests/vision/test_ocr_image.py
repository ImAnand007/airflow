from __future__ import annotations

from dataclasses import dataclass

from runtime.host import ocr_scale, recognition


@dataclass(frozen=True)
class FakeHandler:
    kind: str
    image: object
    options: object


class FakeAllocator:
    def __init__(self, created: list[FakeHandler]) -> None:
        self._created = created

    def initWithCGImage_options_(self, image: object, options: object) -> FakeHandler:
        handler = FakeHandler("cg", image, options)
        self._created.append(handler)
        return handler

    def initWithCIImage_options_(self, image: object, options: object) -> FakeHandler:
        handler = FakeHandler("ci", image, options)
        self._created.append(handler)
        return handler


class FakeRequestHandlerClass:
    def __init__(self, created: list[FakeHandler]) -> None:
        self._created = created
        self.allocations = 0

    def alloc(self) -> FakeAllocator:
        self.allocations += 1
        return FakeAllocator(self._created)


class FakeVision:
    def __init__(self) -> None:
        self.created: list[FakeHandler] = []
        self.VNImageRequestHandler = FakeRequestHandlerClass(self.created)


def test_a_scaled_ci_image_wrapper_is_passed_to_vision_as_a_ci_image() -> None:
    vision = FakeVision()
    ci_image = object()
    wrapped = ocr_scale.ScaledImage(ci_image, 800, 600)

    handler = recognition._create_vision_handler(vision, wrapped)

    assert handler == FakeHandler("ci", ci_image, {})
    assert vision.created == [handler]
    assert vision.VNImageRequestHandler.allocations == 1


def test_a_regular_image_is_still_passed_to_vision_as_a_cg_image() -> None:
    vision = FakeVision()
    image = object()

    handler = recognition._create_vision_handler(vision, image)

    assert handler == FakeHandler("cg", image, {})
    assert vision.created == [handler]
    assert vision.VNImageRequestHandler.allocations == 1
