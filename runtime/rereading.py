from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass

from .host.levels import ACCURATE_LEVEL, Label, TextReader
from .host.ocrbridge import OcrGraphics


@dataclass(frozen=True)
class _Reading:
    size: tuple[int, int]
    signature: str
    languages: tuple[str, ...]
    level: str


class RereadWords:
    def __init__(self, read: TextReader, graphics: OcrGraphics) -> None:
        self._read = read
        self._graphics = graphics
        self._last: tuple[_Reading, tuple[Label, ...]] | None = None

    def __call__(self, image: object, languages: Sequence[str] | None = None,
                 level: str = ACCURATE_LEVEL) -> list[Label]:
        """Read the labels of an image, recognizing it again unless the same pixels gave labels the last time.

        A pass that gave no labels is never kept: the recognizer answers so when it fails too.
        """
        reading = self._reading(image, tuple(languages or ()), level)
        last = self._last
        if reading is not None and last is not None and last[0] == reading:
            return list(last[1])

        labels = self._read(image, languages, level=level)
        self._last = (reading, tuple(labels)) if reading is not None and labels else None

        return labels

    def _reading(self, image: object, languages: tuple[str, ...], level: str) -> _Reading | None:
        picture = self._graphics.to_picture(image)
        if picture is None:
            return None

        return _Reading(picture.size, hashlib.sha256(picture.tobytes()).hexdigest(), languages, level)
