from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from ..host.levels import ACCURATE_LEVEL, FAST_LEVEL, UI_LEVEL, Label

if TYPE_CHECKING:
    from PIL import Image

PixelBox = tuple[int, int, int, int]
SUPPORTED_LEVELS = (UI_LEVEL, FAST_LEVEL, ACCURATE_LEVEL)
NORMALIZED_BOUNDS_SLACK = 1e-6


class Pixels(Protocol):
    def __call__(self, image: object) -> Image.Image | None:
        """Return a normalized RGB Pillow image, or None when normalization fails."""
        ...


class Crop(Protocol):
    def __call__(self, image: Image.Image, box: PixelBox) -> Image.Image | None:
        """Return the pixels in a box of a normalized RGB image, or None on failure."""
        ...


def _finite_float(candidate: object) -> float | None:
    if isinstance(candidate, bool) or not isinstance(candidate, (int, float)):
        return None

    try:
        number = float(candidate)
    except OverflowError:
        return None

    return number if math.isfinite(number) else None


def _validated_box(box: object) -> list[float] | None:
    if not isinstance(box, (tuple, list)) or len(box) != 4:
        return None

    coordinates: list[float] = []
    for coordinate in box:
        number = _finite_float(coordinate)
        if number is None:
            return None
        coordinates.append(number)

    left, top, width, height = coordinates
    is_outside_bounds = (
        left < -NORMALIZED_BOUNDS_SLACK or top < -NORMALIZED_BOUNDS_SLACK
        or left + width > 1.0 + NORMALIZED_BOUNDS_SLACK or top + height > 1.0 + NORMALIZED_BOUNDS_SLACK)
    if width <= 0 or height <= 0 or is_outside_bounds:
        return None

    return coordinates


@dataclass(frozen=True, slots=True)
class RecognitionSettings:
    languages: tuple[str, ...] | None = None
    min_confidence: float = 0.4
    max_words_per_line: int = 8
    level: str = UI_LEVEL

    def __post_init__(self) -> None:
        if self.languages is not None:
            if not isinstance(self.languages, tuple):
                raise ValueError("languages must be a tuple of language codes or None")
            if not all(isinstance(language, str) and language.strip() for language in self.languages):
                raise ValueError("languages must contain non-empty language codes")

        confidence = _finite_float(self.min_confidence)
        if confidence is None or not 0.0 <= confidence <= 1.0:
            raise ValueError("min_confidence must be between 0 and 1")

        if type(self.max_words_per_line) is not int or self.max_words_per_line < 1:
            raise ValueError("max_words_per_line must be a positive integer")

        if self.level not in SUPPORTED_LEVELS:
            raise ValueError(f"unsupported recognition level: {self.level!r}")


@dataclass(frozen=True, slots=True)
class Identity:
    pid: int
    bundle: str
    window: str
    document: str
    frame: tuple[float, float, float, float]
    image_size: tuple[int, int]
    settings: RecognitionSettings

    def __post_init__(self) -> None:
        if type(self.pid) is not int or self.pid <= 0:
            raise ValueError("pid must be a positive integer")

        if not isinstance(self.bundle, str) or not self.bundle.strip():
            raise ValueError("bundle must be a non-empty string")

        if not isinstance(self.window, str) or not isinstance(self.document, str):
            raise ValueError("window and document must be strings")

        frame = self.frame
        if (not isinstance(frame, tuple) or len(frame) != 4
                or any(_finite_float(coordinate) is None for coordinate in frame)):
            raise ValueError("frame must be a tuple of four finite numbers")

        if frame[2] <= 0 or frame[3] <= 0:
            raise ValueError("frame width and height must be positive")

        size = self.image_size
        if (not isinstance(size, tuple) or len(size) != 2
                or not all(type(side) is int and side > 0 for side in size)):
            raise ValueError("image_size must be a tuple of two positive integers")

        if not isinstance(self.settings, RecognitionSettings):
            raise ValueError("settings must be RecognitionSettings")


def validated_labels(labels: object) -> list[Label] | None:
    """Validate recognizer output at the boundary, returning None when malformed."""
    if not isinstance(labels, Sequence) or isinstance(labels, (str, bytes, bytearray)):
        return None

    validated: list[Label] = []
    for label in labels:
        if not isinstance(label, (tuple, list)) or len(label) != 2:
            return None

        text, box = label
        if not isinstance(text, str):
            return None

        coordinates = _validated_box(box)
        if coordinates is None:
            return None

        validated.append((text, coordinates))

    return validated


def copy_labels(labels: Sequence[Label]) -> list[Label]:
    """Copy labels and boxes so callers cannot mutate cached readings."""
    return [(text, list(box)) for text, box in labels]
