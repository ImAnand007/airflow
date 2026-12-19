from __future__ import annotations

import math

SCALES = (1, 2)
WINDOW_WIDTH = 640
WINDOW_HEIGHT = 400
WINDOW_FRAME: tuple[float, float, float, float] = (0.0, 0.0, float(WINDOW_WIDTH), float(WINDOW_HEIGHT))
BACKGROUND_COLOR = (244, 246, 250)
FONT_NAME = b"Helvetica"
Color = tuple[int, int, int]
Frame = tuple[float, float, float, float]
Shape = tuple[str, Frame, Color]
Label = tuple[str, tuple[float, float], float, Color]
Scene = tuple[Frame, Color, tuple[Shape, ...], tuple[Shape, ...], tuple[Label, ...]]

SHAPES: tuple[Shape, ...] = (
    ("header", (24.0, 16.0, 592.0, 44.0), (208, 220, 236)),
    ("sidebar", (24.0, 76.0, 132.0, 304.0), (226, 234, 242)),
)
MARKERS: tuple[Shape, ...] = (
    ("top_left", (36.0, 28.0, 16.0, 12.0), (220, 44, 44)),
    ("top_right", (590.0, 68.0, 14.0, 14.0), (30, 168, 78)),
    ("bottom_left", (58.0, 350.0, 16.0, 12.0), (42, 88, 224)),
    ("bottom_right", (548.0, 342.0, 12.0, 12.0), (232, 184, 28)),
)
LABELS: tuple[Label, ...] = (
    ("Send / Enviar", (188.0, 44.0), 16.0, (20, 24, 32)),
    ("Guardar", (44.0, 108.0), 14.0, (24, 28, 36)),
    ("Configuración", (44.0, 238.0), 13.0, (24, 28, 36)),
    ("¿Qué es esto?", (44.0, 290.0), 12.0, (24, 28, 36)),
    ("Search / Buscar", (208.0, 304.0), 14.0, (44, 24, 12)),
)
SCENE: Scene = WINDOW_FRAME, BACKGROUND_COLOR, SHAPES, MARKERS, LABELS


def is_finite_number(number: object) -> bool:
    """Return whether a value is a finite number and not a boolean."""
    if isinstance(number, bool) or not isinstance(number, (int, float)):
        return False

    return math.isfinite(float(number))


def require_platform_host(platform: str | None = None) -> object:
    """Return the Core Graphics module or raise a clear error when the macOS host is unavailable."""
    try:
        if platform not in (None, "darwin"):
            raise NotImplementedError

        from runtime import host
        host.current()
        if not all(map(__import__, ("Quartz", "AppKit"))):
            raise NotImplementedError
    except (ImportError, NotImplementedError) as error:
        raise RuntimeError("the pointer pixel benchmark needs the macOS platform host") from error

    return __import__("Quartz")


def validate_frame(frame: object) -> Frame:
    """Return a frame as four finite numbers with positive width and height."""
    if not _has_four_finite_numbers(frame):
        raise ValueError("a frame needs four finite numbers")

    left, top, width, height = (float(coordinate) for coordinate in frame)
    if width <= 0 or height <= 0:
        raise ValueError("frame width and height must be positive")

    return left, top, width, height


def _has_four_finite_numbers(values: object) -> bool:
    return isinstance(values, (list, tuple)) and len(values) == 4 and all(map(is_finite_number, values))


def validate_color(color: object) -> Color:
    """Return a color as three integer channel values from zero to 255."""
    if not isinstance(color, (list, tuple)) or len(color) != 3:
        raise ValueError("a color needs three channels")

    if not all(_is_channel(channel) for channel in color):
        raise ValueError("color channels must be integers from zero to 255")

    return int(color[0]), int(color[1]), int(color[2])


def _is_channel(channel: object) -> bool:
    return not isinstance(channel, bool) and isinstance(channel, int) and 0 <= channel <= 255


def validate_scene(scene: Scene) -> None:
    """Reject an invalid synthetic scene before rendering or measuring it."""
    window, background, shapes, markers, labels = scene
    window = validate_frame(window)
    validate_color(background)

    if not shapes or not markers or not labels:
        raise ValueError("a scene needs shapes, markers and labels")

    _validate_shape_names(shapes, markers)
    for shape in (*shapes, *markers):
        _validate_shape(window, shape)
    _validate_marker_colors(background, markers)
    for label in labels:
        _validate_label(window, label)


def _validate_shape_names(shapes: tuple[Shape, ...], markers: tuple[Shape, ...]) -> None:
    names = [shape[0] for shape in (*shapes, *markers)]
    if any(not name.strip() for name in names) or len(set(names)) != len(names):
        raise ValueError("shape names invalid")


def _validate_shape(window: Frame, shape: Shape) -> None:
    name, frame, color = shape
    validate_color(color)
    frame = validate_frame(frame)
    if not _frame_inside(frame, window):
        raise ValueError(f"{name} must stay inside the window frame")


def _frame_inside(frame: Frame, window: Frame) -> bool:
    right = frame[0] + frame[2] <= window[0] + window[2]
    bottom = frame[1] + frame[3] <= window[1] + window[3]
    return frame[0] >= window[0] and frame[1] >= window[1] and right and bottom


def _validate_marker_colors(background: Color, markers: tuple[Shape, ...]) -> None:
    marker_colors = {shape[2] for shape in markers}
    if len(marker_colors) != len(markers) or background in marker_colors:
        raise ValueError("marker colors are invalid")


def _validate_label(window: Frame, label: Label) -> None:
    text, point, size, color = label
    validate_color(color)
    if not isinstance(text, str) or not text.strip():
        raise ValueError("invalid label")

    if not is_finite_number(size) or float(size) <= 0:
        raise ValueError("invalid label")

    if not _point_inside(point, window):
        raise ValueError("invalid label")


def _point_inside(point: object, window: Frame) -> bool:
    if not isinstance(point, (list, tuple)) or len(point) != 2:
        return False

    if not all(map(is_finite_number, point)):
        return False

    across, down = float(point[0]), float(point[1])
    return window[0] <= across <= window[0] + window[2] and window[1] <= down <= window[1] + window[3]


def scene_for_size(width: int, height: int) -> Scene:
    """Return the synthetic scene laid out for a logical window size in points."""
    if any(isinstance(side, bool) or not isinstance(side, int) or side < 1 for side in (width, height)):
        raise ValueError("width and height must be positive integers")

    if (width, height) == (WINDOW_WIDTH, WINDOW_HEIGHT):
        return SCENE

    across, down = width / WINDOW_WIDTH, height / WINDOW_HEIGHT
    shapes = tuple(_scale_shape(shape, across, down) for shape in SHAPES)
    markers = tuple(_scale_shape(shape, across, down) for shape in MARKERS)
    labels = tuple(_scale_label(label, across, down) for label in LABELS)
    window = (0.0, 0.0, float(width), float(height))

    return window, BACKGROUND_COLOR, shapes, markers, labels


def _scale_shape(shape: Shape, across: float, down: float) -> Shape:
    name, frame, color = shape
    return name, _scale_frame(frame, across, down), color


def _scale_frame(frame: Frame, across: float, down: float) -> Frame:
    left, top, width, height = frame
    return left * across, top * down, width * across, height * down


def _scale_label(label: Label, across: float, down: float) -> Label:
    text, position, size, color = label
    scaled_position = position[0] * across, position[1] * down
    return text, scaled_position, round(size * min(across, down), 3), color


def build_window_image(scene: Scene, scale: int) -> object:
    """Draw a synthetic scene as an in-memory Core Graphics window image."""
    Quartz = require_platform_host()
    validate_scene(scene)
    if isinstance(scale, bool) or not isinstance(scale, int) or scale not in SCALES:
        raise ValueError(f"scale must be one of {SCALES}")

    window, background, shapes, markers, labels = scene
    width, height = round(window[2] * scale), round(window[3] * scale)
    context = Quartz.CGBitmapContextCreate(
        None,
        width,
        height,
        8,
        width * 4,
        Quartz.CGColorSpaceCreateDeviceRGB(),
        Quartz.kCGImageAlphaNoneSkipFirst | Quartz.kCGBitmapByteOrder32Little,
    )
    if context is None:
        raise RuntimeError("the synthetic window bitmap could not be created")

    fill_shapes = ((window, background), *((shape[1], shape[2]) for shape in (*shapes, *markers)))
    for frame, color in fill_shapes:
        left, top = (frame[0] - window[0]) * scale, (frame[1] - window[1]) * scale
        rectangle = left, window[3] * scale - top - frame[3] * scale, frame[2] * scale, frame[3] * scale
        Quartz.CGContextSetRGBFillColor(context, color[0] / 255.0, color[1] / 255.0, color[2] / 255.0, 1.0)
        Quartz.CGContextFillRect(context, Quartz.CGRectMake(*rectangle))

    for text, position, size, color in labels:
        Quartz.CGContextSetRGBFillColor(context, color[0] / 255.0, color[1] / 255.0, color[2] / 255.0, 1.0)
        Quartz.CGContextSelectFont(context, FONT_NAME, size * scale, Quartz.kCGEncodingMacRoman)
        left = (position[0] - window[0]) * scale
        baseline = (window[1] + window[3] - position[1]) * scale
        encoded = text.encode("mac_roman")
        Quartz.CGContextShowTextAtPoint(context, left, baseline, encoded, len(encoded))

    return Quartz.CGBitmapContextCreateImage(context)
