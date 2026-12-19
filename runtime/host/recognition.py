from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol


Label = tuple[str, list[float]]
UI_LEVEL = "ui"
FAST_LEVEL = "fast"
ACCURATE_LEVEL = "accurate"


class RecognitionPass(Protocol):
    def __call__(self, level: str) -> list[Label]:
        """Read labels from one image at one recognition level."""


class ImageDecoder(Protocol):
    def __call__(self, encoded: bytes) -> object | None:
        """Decode image bytes into an image, or None when they cannot be decoded."""


class TextReader(Protocol):
    def __call__(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                  max_words_per_line: int = 8, level: str = UI_LEVEL) -> list[Label]:
        """Read labels in an image at a recognition level."""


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


def _has_usable_label(labels: Sequence[Label]) -> bool:
    for text, box in labels:
        if text.strip() and box[2] > 0 and box[3] > 0:
            return True

    return False


def recognize_levels(level: str, run: RecognitionPass) -> list[Label]:
    """Read labels at a recognition level, falling back to accurate for UI text.

    "ui" runs fast once and runs accurate only when fast finds no usable label. "fast" and
    "accurate" run that level once. Any other level is rejected.

    Args:
        level: "ui", "fast" or "accurate".
        run: Performs one recognizer pass at the requested level.

    Returns:
        The labels the selected passes found.

    Raises:
        ValueError: When level is not one of the supported levels.
    """
    if level == UI_LEVEL:
        labels = run(FAST_LEVEL)
        if _has_usable_label(labels):
            return labels

        return run(ACCURATE_LEVEL)

    if level in (FAST_LEVEL, ACCURATE_LEVEL):
        return run(level)

    raise ValueError(f"unsupported recognition level: {level!r}")


def _vision_pass(image: object, languages: Sequence[str] | None, min_confidence: float,
                 max_words_per_line: int, level: str) -> list[Label]:
    import Vision
    request = Vision.VNRecognizeTextRequest.alloc().init()
    level_constant = (Vision.VNRequestTextRecognitionLevelFast if level == FAST_LEVEL
                      else Vision.VNRequestTextRecognitionLevelAccurate)
    request.setRecognitionLevel_(level_constant)
    request.setUsesLanguageCorrection_(False)          # names and labels, not prose: do not "correct" them
    if languages:
        request.setRecognitionLanguages_(list(languages))
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(image, {})
    ok, _ = handler.performRequests_error_([request], None)
    if not ok:
        return []
    out: list[Label] = []

    def box(b) -> list[float]:
        return [float(b.origin.x), 1.0 - float(b.origin.y) - float(b.size.height), float(b.size.width), float(b.size.height)]

    for obs in request.results() or []:
        candidates = obs.topCandidates_(1)
        if not candidates:
            continue
        best = candidates[0]
        text = str(best.string()).strip()
        if not text or float(best.confidence()) < min_confidence:
            continue
        out.append((text, box(obs.boundingBox())))
        words = text.split()
        if not 2 <= len(words) <= max_words_per_line:
            continue
        at = 0
        for word in words:
            start = text.index(word, at)
            at = start + len(word)
            if len(word) < 3:
                continue
            found = best.boundingBoxForRange_error_((start, len(word)), None)
            rect = found[0] if isinstance(found, tuple) else found
            if rect is not None:
                out.append((word, box(rect.boundingBox())))
    return out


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
