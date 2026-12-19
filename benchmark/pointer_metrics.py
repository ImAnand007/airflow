from __future__ import annotations

from dataclasses import dataclass

from PIL import Image

from benchmark.pointer_pixels import (
    MarkerCheck,
    compare_markers,
    mean_absolute_channel_difference,
    validate_scene,
)
from benchmark.pointer_scene import Frame, Scene

MINIMUM_TEXT_CONTRAST = 0.05
MINIMUM_TEXT_CONTRAST_RATIO = 0.8
TEXT_ASCENT_SCALE = 1.1
TEXT_DESCENT_SCALE = 0.4
TEXT_WIDTH_SCALE = 0.72
TEXT_WIDTH_PADDING = 2.0


@dataclass(frozen=True)
class SmallTextCheck:
    text: str
    size_in_points: float
    current_contrast: float
    direct_contrast: float
    contrast_ratio: float
    difference: float
    matches: bool


@dataclass(frozen=True)
class QualitySummary:
    orientation_matches: bool
    marker_checks: tuple[MarkerCheck, ...]
    small_text_checks: tuple[SmallTextCheck, ...]
    small_text_matches: bool
    difference_red: float
    difference_green: float
    difference_blue: float
    difference_overall: float


def compare_quality(current: Image.Image, direct: Image.Image, scene: Scene) -> QualitySummary:
    """Compare marker, orientation, small text and pixel agreement of two RGB pictures."""
    if current.mode != "RGB" or direct.mode != "RGB" or current.size != direct.size:
        raise ValueError("images must be RGB and match in size")

    marker_checks = compare_markers(current, direct, scene)
    small_text_checks = compare_small_text(current, direct, scene)
    red, green, blue, overall = mean_absolute_channel_difference(current, direct)

    return QualitySummary(
        orientation_matches=all(check.matches for check in marker_checks),
        marker_checks=marker_checks,
        small_text_checks=small_text_checks,
        small_text_matches=all(check.matches for check in small_text_checks),
        difference_red=red,
        difference_green=green,
        difference_blue=blue,
        difference_overall=overall,
    )


def compare_small_text(
    current: Image.Image, direct: Image.Image, scene: Scene
) -> tuple[SmallTextCheck, ...]:
    """Compare contrast and difference of every label region between two RGB pictures."""
    validate_scene(scene)
    if current.mode != "RGB" or direct.mode != "RGB" or current.size != direct.size:
        raise ValueError("images must be RGB and match in size")

    window, _, _, _, labels = scene
    checks = []
    for text, point, size_in_points, _ in labels:
        box = _text_box(window, point, float(size_in_points), text, current.size)
        current_contrast = _contrast(current, box)
        direct_contrast = _contrast(direct, box)
        ratio = round(direct_contrast / current_contrast, 4) if current_contrast > 0 else 0.0
        difference = mean_absolute_channel_difference(current.crop(box), direct.crop(box))[3]
        matches = _has_readable_text(current_contrast, direct_contrast)
        checks.append(SmallTextCheck(
            text=text,
            size_in_points=float(size_in_points),
            current_contrast=current_contrast,
            direct_contrast=direct_contrast,
            contrast_ratio=ratio,
            difference=difference,
            matches=matches,
        ))

    return tuple(checks)


def _has_readable_text(current_contrast: float, direct_contrast: float) -> bool:
    if current_contrast < MINIMUM_TEXT_CONTRAST or direct_contrast < MINIMUM_TEXT_CONTRAST:
        return False

    return direct_contrast >= current_contrast * MINIMUM_TEXT_CONTRAST_RATIO


def _text_box(
    window: Frame,
    point: tuple[float, float],
    size_in_points: float,
    text: str,
    image_size: tuple[int, int],
) -> tuple[int, int, int, int]:
    left = point[0] - window[0]
    top = point[1] - size_in_points * TEXT_ASCENT_SCALE - window[1]
    right = point[0] + len(text) * size_in_points * TEXT_WIDTH_SCALE + TEXT_WIDTH_PADDING - window[0]
    bottom = point[1] + size_in_points * TEXT_DESCENT_SCALE - window[1]
    width, height = image_size
    across_x = width / window[2]
    across_y = height / window[3]
    x0 = max(0, min(width - 1, round(left * across_x)))
    y0 = max(0, min(height - 1, round(top * across_y)))
    x1 = max(x0 + 1, min(width, round(right * across_x)))
    y1 = max(y0 + 1, min(height, round(bottom * across_y)))

    return x0, y0, x1, y1


def _contrast(image: Image.Image, box: tuple[int, int, int, int]) -> float:
    minimum, maximum = image.crop(box).convert("L").getextrema()

    return round((maximum - minimum) / 255.0, 4)
