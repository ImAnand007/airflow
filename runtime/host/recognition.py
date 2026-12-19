from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from ..selection import utf16_range
from .levels import (ACCURATE_LEVEL as ACCURATE_LEVEL, FAST_LEVEL as FAST_LEVEL, ImageDecoder as ImageDecoder,
                     Label as Label, RecognitionPass as RecognitionPass, TextReader as TextReader,
                     UI_LEVEL as UI_LEVEL, recognize_levels as recognize_levels)
from .ocr_scale import ScaledImage


class ScreenAccess(Protocol):
    def is_denied(self) -> bool:
        """Whether screen access is denied for this process."""


_screen_access: ScreenAccess | None = None


def use_screen_access(screen_access: ScreenAccess) -> None:
    """Install a one-way screen access gate; once installed it cannot be replaced.

    Args:
        screen_access: Gate that can deny screen access.
    """
    global _screen_access
    if _screen_access is None:
        _screen_access = screen_access


def is_screen_access_denied() -> bool:
    """Whether the installed screen access gate denies access."""
    return _screen_access is not None and _screen_access.is_denied()


def available() -> bool:
    """Whether this process may look at the screen."""
    if is_screen_access_denied():
        return False

    try:
        import Quartz
        return bool(Quartz.CGPreflightScreenCaptureAccess())
    except Exception:  # noqa: BLE001
        return False


def window_of(pid: int) -> tuple[int, list[float]] | None:
    """(window id, [x, y, w, h] in screen points) of the window of a process that is being worked
    in: of its normal windows, the one accessibility calls its focused window, else the frontmost.
    A browser in full screen keeps its toolbar in windows of their own, in front of the page."""
    if is_screen_access_denied():
        return None

    import Quartz
    infos = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
                                              Quartz.kCGNullWindowID) or []
    candidates = []
    for w in infos:                                    # front to back
        if w.get("kCGWindowOwnerPID") != pid or w.get("kCGWindowLayer") != 0:
            continue
        b = w.get("kCGWindowBounds") or {}
        frame = [float(b.get("X", 0)), float(b.get("Y", 0)), float(b.get("Width", 0)), float(b.get("Height", 0))]
        if frame[2] >= 80 and frame[3] >= 60:
            candidates.append((int(w.get("kCGWindowNumber")), frame))
    return the_focused(candidates, focused_frame(pid) if len(candidates) > 1 else None)


def the_focused(candidates: list[tuple[int, list[float]]], focused: list[float] | None) -> tuple[int, list[float]] | None:
    """Of a process's windows, front to back, the one that covers most of its focused window's
    frame; the frontmost when that frame is not known or none of them touches it."""
    if not candidates:
        return None
    if focused is None:
        return candidates[0]

    def shared(frame: list[float]) -> float:
        w = min(frame[0] + frame[2], focused[0] + focused[2]) - max(frame[0], focused[0])
        h = min(frame[1] + frame[3], focused[1] + focused[3]) - max(frame[1], focused[1])
        return max(0.0, w) * max(0.0, h)

    best = max(candidates, key=lambda c: shared(c[1]))       # max keeps the first of equals: the frontmost
    return best if shared(best[1]) > 0 else candidates[0]


def focused_frame(pid: int) -> list[float] | None:
    """[x, y, w, h] of the window accessibility calls focused (else main) in a process, None when it does not say."""
    if is_screen_access_denied():
        return None

    try:
        import ApplicationServices as AS
        app = AS.AXUIElementCreateApplication(pid)
        for name in ("AXFocusedWindow", "AXMainWindow"):
            err, window = AS.AXUIElementCopyAttributeValue(app, name, None)
            if err != 0 or window is None:
                continue
            _, at = AS.AXUIElementCopyAttributeValue(window, "AXPosition", None)
            _, size = AS.AXUIElementCopyAttributeValue(window, "AXSize", None)
            ok_at, point = AS.AXValueGetValue(at, AS.kAXValueCGPointType, None)
            ok_size, extent = AS.AXValueGetValue(size, AS.kAXValueCGSizeType, None)
            if ok_at and ok_size:
                return [float(point.x), float(point.y), float(extent.width), float(extent.height)]
    except Exception:  # noqa: BLE001  not being told is not a failure: the frontmost window is taken
        pass
    return None


def window_numbered(number: int) -> list[float] | None:
    """[x, y, w, h] in screen points of the window with this number, wherever it is in the stack."""
    if is_screen_access_denied():
        return None

    import Quartz
    for w in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionIncludingWindow, number) or []:
        b = w.get("kCGWindowBounds") or {}
        return [float(b.get("X", 0)), float(b.get("Y", 0)), float(b.get("Width", 0)), float(b.get("Height", 0))]
    return None


def grab(pid: int) -> tuple[object | None, list[float] | None]:
    """(image, frame) of the window of `pid` that is being worked in: the one a command is pinned to
    when there is one (it may be behind another window of the same app), else its front window.
    Only that window, at full resolution."""
    if is_screen_access_denied():
        return None, None

    import Quartz
    from .. import target as command_target
    pinned = command_target.current()
    found = None
    if pinned is not None and pinned.pid == pid and pinned.window_number:
        frame = window_numbered(pinned.window_number)
        found = (pinned.window_number, frame) if frame else None
    else:
        found = window_of(pid)
    if found is None:
        return None, None
    number, frame = found
    image = Quartz.CGWindowListCreateImage(Quartz.CGRectNull, Quartz.kCGWindowListOptionIncludingWindow, number,
                                           Quartz.kCGWindowImageBoundsIgnoreFraming | Quartz.kCGWindowImageBestResolution)
    return image, frame


def _create_vision_handler(vision: object, image: object) -> object:
    allocator = vision.VNImageRequestHandler.alloc()
    if isinstance(image, ScaledImage):
        return allocator.initWithCIImage_options_(image.ci_image, {})

    return allocator.initWithCGImage_options_(image, {})


@dataclass(frozen=True)
class _RecognitionOptions:
    image: object
    languages: Sequence[str] | None
    min_confidence: float
    max_words_per_line: int
    level: str


def _vision_pass(image: object, languages: Sequence[str] | None, min_confidence: float,
                 max_words_per_line: int, level: str) -> list[Label]:
    import objc
    import Vision

    options = _RecognitionOptions(image, languages, min_confidence, max_words_per_line, level)

    return _recognize_inside_pool(objc, Vision, options)


def _recognize_inside_pool(objc_module: object, vision: object, options: _RecognitionOptions) -> list[Label]:
    """Run one Apple Vision recognition pass inside a scoped autorelease pool."""
    with objc_module.autorelease_pool():
        return _recognize(vision, options)


def _recognize(vision: object, options: _RecognitionOptions) -> list[Label]:
    request = _build_request(vision, options)
    handler = _create_vision_handler(vision, options.image)
    ok, _ = handler.performRequests_error_([request], None)
    if not ok:
        return []

    return _labels_from_results(request.results() or [], options)


def _build_request(vision: object, options: _RecognitionOptions) -> object:
    request = vision.VNRecognizeTextRequest.alloc().init()
    level_constant = (vision.VNRequestTextRecognitionLevelFast if options.level == FAST_LEVEL
                      else vision.VNRequestTextRecognitionLevelAccurate)
    request.setRecognitionLevel_(level_constant)
    request.setUsesLanguageCorrection_(False)          # names and labels, not prose: do not "correct" them
    if options.languages:
        request.setRecognitionLanguages_(list(options.languages))

    return request


def _labels_from_results(results: Sequence[object], options: _RecognitionOptions) -> list[Label]:
    labels: list[Label] = []
    for observation in results:
        labels.extend(_labels_from_observation(observation, options))

    return labels


def _labels_from_observation(observation: object, options: _RecognitionOptions) -> list[Label]:
    candidates = observation.topCandidates_(1)
    if not candidates:
        return []

    best = candidates[0]
    original_text = str(best.string())
    text = original_text.strip()
    if not text or float(best.confidence()) < options.min_confidence:
        return []

    labels: list[Label] = [(text, _box(observation.boundingBox()))]
    labels.extend(_word_labels(best, original_text, options))
    return labels


def _word_labels(best: object, text: str, options: _RecognitionOptions) -> list[Label]:
    if options.max_words_per_line < 2:
        return []

    words = text.split()
    if not 2 <= len(words) <= options.max_words_per_line:
        return []

    labels: list[Label] = []
    at = 0
    for word in words:
        start = text.index(word, at)
        at = start + len(word)
        if len(word) < 3:
            continue
        found = best.boundingBoxForRange_error_(utf16_range(text, start, len(word)), None)
        rect = found[0] if isinstance(found, tuple) else found
        if rect is not None:
            labels.append((word, _box(rect.boundingBox())))

    return labels


def _box(box: object) -> list[float]:
    return [float(box.origin.x), 1.0 - float(box.origin.y) - float(box.size.height),
            float(box.size.width), float(box.size.height)]


def read_text(image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
              max_words_per_line: int = 8, level: str = UI_LEVEL) -> list[Label]:
    """[(text, [x, y, w, h])] with boxes as fractions of the image, origin at the top left: every
    line of text, and each word of a short line (a row of menu names is one line to the
    recogniser, and the user asks for one of the names). `level` is "ui" by default: a fast pass
    for UI labels, then accurate only when fast finds no usable label. "accurate" and "fast"
    force that level alone."""

    def run(chosen_level: str) -> list[Label]:
        return _vision_pass(image, languages, min_confidence, max_words_per_line, chosen_level)

    return recognize_levels(level, run)


def to_pil(image: object) -> object:
    """A Quartz image as a PIL one, for the vision model."""
    import io

    import AppKit
    from PIL import Image
    rep = AppKit.NSBitmapImageRep.alloc().initWithCGImage_(image)
    data = rep.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, None)
    return Image.open(io.BytesIO(bytes(data))).convert("RGB")


def _decode_image(encoded: bytes) -> object | None:
    import Quartz

    source = Quartz.CGImageSourceCreateWithData(encoded, None)
    if source is None:
        return None

    return Quartz.CGImageSourceCreateImageAtIndex(source, 0, None)


def recognize_lines(encoded: bytes, decode: ImageDecoder = _decode_image,
                    read: TextReader = read_text) -> list[Label]:
    """Recognize whole lines in a previously authorized image without another capture."""
    image = decode(encoded)
    if image is None:
        return []

    from .. import vision

    settings = vision.settings()
    return read(image, settings["languages"], settings["min_confidence"], max_words_per_line=1,
                level=ACCURATE_LEVEL)
