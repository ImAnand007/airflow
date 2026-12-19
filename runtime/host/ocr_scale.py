from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Protocol

from .. import ground

Frame = list[float] | tuple[float, float, float, float]
ImageSize = tuple[int, int]

UPSCALE_FACTOR = 2
MAXIMUM_SOURCE_EDGE = 2560
MAXIMUM_SOURCE_PIXELS = 4_000_000
MAXIMUM_OUTPUT_EDGE = MAXIMUM_SOURCE_EDGE * UPSCALE_FACTOR
MAXIMUM_OUTPUT_PIXELS = MAXIMUM_SOURCE_PIXELS * UPSCALE_FACTOR * UPSCALE_FACTOR
LANCZOS_FILTER_NAME = "CILanczosScaleTransform"
INPUT_IMAGE_KEY = "inputImage"
INPUT_SCALE_KEY = "inputScale"
INPUT_ASPECT_RATIO_KEY = "inputAspectRatio"
IDENTITY_ASPECT_RATIO = 1.0
CONTEXT_SCALE_METHOD_NAME = "createCGImage_fromRect_"


class TextGraphics(Protocol):
    def image_size(self, image: object) -> ImageSize | None:
        """The pixel width and height of an image."""
        ...

    def scale_image(self, image: object, width: int, height: int) -> object | None:
        """Upscale an image to the requested pixel width and height."""
        ...


class _ContextCache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._context: object | None = None

    def acquire(self, create: Callable[[], object | None]) -> object | None:
        """Return the shared context, creating it once when usable."""
        if self._context is not None:
            return self._context

        with self._lock:
            if self._context is None:
                self._context = create()

            return self._context

    def discard(self, context: object) -> None:
        """Forget a context that failed so the next call can create a replacement."""
        with self._lock:
            if self._context is context:
                self._context = None


class _CoreImageGraphics:
    def __init__(self, quartz: object | None = None, objc_module: object | None = None) -> None:
        self._quartz = quartz
        self._objc = objc_module
        self._contexts = _ContextCache()

    def image_size(self, image: object) -> ImageSize | None:
        try:
            quartz = self._quartz_module()
            width = int(quartz.CGImageGetWidth(image))
            height = int(quartz.CGImageGetHeight(image))
        except Exception:  # noqa: BLE001 any platform failure leaves the image size unknown
            return None

        if width < 1 or height < 1:
            return None

        return width, height

    def scale_image(self, image: object, width: int, height: int) -> object | None:
        try:
            quartz = self._quartz_module()
            objc = self._objc_module()
            # Worker threads may have no pool; draining it releases temporary Core Image objects.
            with objc.autorelease_pool():
                return self._scaled_image(quartz, image, width, height)
        except Exception:  # noqa: BLE001 any platform failure falls back to the captured image
            return None

    def _quartz_module(self) -> object:
        if self._quartz is not None:
            return self._quartz

        import Quartz

        return Quartz

    def _objc_module(self) -> object:
        if self._objc is not None:
            return self._objc

        import objc

        return objc

    def _scaled_image(self, quartz: object, image: object, width: int, height: int) -> object | None:
        context = self._contexts.acquire(lambda: _create_context(quartz))
        if context is None:
            return None

        return self._scale_with_context(quartz, context, image, width, height)

    def _scale_with_context(self, quartz: object, context: object, image: object,
                            width: int, height: int) -> object | None:
        source = quartz.CIImage.alloc().initWithCGImage_(image)
        if source is None:
            return None

        lanczos = _lanczos_filter(quartz, source)
        if lanczos is None:
            return None

        output = lanczos.outputImage()
        if output is None:
            return None

        try:
            scaled = context.createCGImage_fromRect_(output, quartz.CGRectMake(0, 0, width, height))
        except Exception:  # noqa: BLE001 a failed context is replaced on the next call
            self._contexts.discard(context)
            return None

        if scaled is None:
            self._contexts.discard(context)

        return scaled


def _create_context(quartz: object) -> object | None:
    try:
        context = quartz.CIContext.contextWithOptions_({})
        if context is None or not callable(getattr(context, CONTEXT_SCALE_METHOD_NAME, None)):
            return None
    except Exception:  # noqa: BLE001 any platform failure means no usable context
        return None

    return context


def _lanczos_filter(quartz: object, source: object) -> object | None:
    lanczos = quartz.CIFilter.filterWithName_(LANCZOS_FILTER_NAME)
    if lanczos is None:
        return None

    lanczos.setValue_forKey_(source, INPUT_IMAGE_KEY)
    lanczos.setValue_forKey_(float(UPSCALE_FACTOR), INPUT_SCALE_KEY)
    lanczos.setValue_forKey_(IDENTITY_ASPECT_RATIO, INPUT_ASPECT_RATIO_KEY)
    return lanczos


_DEFAULT_GRAPHICS = _CoreImageGraphics()


def scale_for_text(image: object, frame: Frame, graphics: TextGraphics | None = None) -> object:
    """Upscale a 1x window image to 2x for text recognition when it is safe.

    Args:
        image: Window image in pixels.
        frame: Window frame in points, [x, y, width, height].
        graphics: Image sizing and scaling adapter; defaults to Core Image.

    Returns:
        The 2x Lanczos image, or the original image when skipped or scaling fails.
    """
    if image is None:
        return image

    active = graphics if graphics is not None else _DEFAULT_GRAPHICS
    size = _safe_image_size(active, image)
    if size is None:
        return image

    target = _target_size(size, frame)
    if target is None:
        return image

    return _scaled_or_original(active, image, target)


def _safe_image_size(graphics: TextGraphics, image: object) -> ImageSize | None:
    try:
        return graphics.image_size(image)
    except Exception:  # noqa: BLE001 any sizing failure leaves the image unchanged
        return None


def _target_size(size: ImageSize, frame: Frame) -> ImageSize | None:
    width, height = size
    if width < 1 or height < 1 or not ground.is_frame(frame):
        return None

    point_width, point_height = frame[2], frame[3]
    if point_width != int(point_width) or point_height != int(point_height):
        return None

    point_size = int(point_width), int(point_height)
    if size == (point_size[0] * UPSCALE_FACTOR, point_size[1] * UPSCALE_FACTOR):
        return None

    if size != point_size or not _fits_limits(size):
        return None

    target = point_size[0] * UPSCALE_FACTOR, point_size[1] * UPSCALE_FACTOR
    if not _fits_output_limits(target):
        return None

    return target


def _fits_limits(size: ImageSize) -> bool:
    width, height = size
    if width > MAXIMUM_SOURCE_EDGE or height > MAXIMUM_SOURCE_EDGE:
        return False

    return width * height <= MAXIMUM_SOURCE_PIXELS


def _fits_output_limits(size: ImageSize) -> bool:
    width, height = size
    if width > MAXIMUM_OUTPUT_EDGE or height > MAXIMUM_OUTPUT_EDGE:
        return False

    return width * height <= MAXIMUM_OUTPUT_PIXELS


def _scaled_or_original(graphics: TextGraphics, image: object, target: ImageSize) -> object:
    try:
        scaled = graphics.scale_image(image, target[0], target[1])
    except Exception:  # noqa: BLE001 any scaling failure falls back to the native image
        return image

    if scaled is None or _safe_image_size(graphics, scaled) != target:
        return image

    return scaled
