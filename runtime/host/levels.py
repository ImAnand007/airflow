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
