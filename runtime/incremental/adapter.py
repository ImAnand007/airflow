from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .. import ground
from ..host import ocrbridge
from ..host.levels import Label, TextReader, UI_LEVEL
from ..host.recognition import read_text
from ..localcapture import LocalCapture
from ..snapshot import Snapshot
from .engine import IncrementalOcr
from .schema import Identity, PixelBox, RecognitionSettings

if TYPE_CHECKING:
    from PIL import Image

DEFAULT_MIN_CONFIDENCE = 0.4
_FAILURES = (AttributeError, ImportError, IndexError, OSError, RuntimeError, TypeError, ValueError)


@dataclass(frozen=True)
class NativeOcrTools:
    """The native graphics adapter and reader used by a command's OCR cache."""

    graphics: ocrbridge.OcrGraphics = ocrbridge.default_graphics()
    read: TextReader = read_text


@dataclass(frozen=True)
class _CroppedNative:
    picture: object
    size: tuple[int, int]


class NativeOcrCache:
    """Incremental OCR cache for one command that reads crops from the original native handle."""

    def __init__(self, tools: NativeOcrTools | None = None) -> None:
        self._tools = tools if tools is not None else NativeOcrTools()
        self._engine = IncrementalOcr(self._normalize, self._crop, self._read_native)
        self._source: object | None = None
        self._picture: Image.Image | None = None

    def clear(self) -> None:
        """Drop cached pixels and labels."""
        self._engine.clear()
        self._source = None
        self._picture = None

    def read(self, snapshot: Snapshot, captured: LocalCapture, configuration: Mapping[str, object]) -> list[Label] | None:
        """Read labels for a verified capture, or None when incremental reading is unsupported."""
        picture = self._convert(captured.image)
        if picture is None:
            self.clear()
            return None

        identity = _identity(snapshot, captured, _settings(configuration), picture.size)
        if identity is None:
            self.clear()
            return None

        self._source = captured.image
        self._picture = picture
        try:
            return self._engine.read(identity, captured.image)
        finally:
            self._source = None
            self._picture = None

    def _convert(self, image: object) -> Image.Image | None:
        try:
            picture = self._tools.graphics.to_picture(image)
        except _FAILURES:
            return None

        if picture is None:
            return None

        return picture if picture.mode == "RGB" else picture.convert("RGB")

    def _normalize(self, image: object) -> Image.Image | None:
        if image is self._source and self._picture is not None:
            return self._picture

        return self._convert(image)

    def _crop(self, image: Image.Image, box: PixelBox) -> _CroppedNative | None:
        if self._source is None:
            return None

        try:
            cropped = self._tools.graphics.crop(self._source, box)
        except _FAILURES:
            return None

        if cropped is None:
            return None

        expected = (box[2] - box[0], box[3] - box[1])
        try:
            has_expected_size = self._tools.graphics.size(cropped) == expected
        except _FAILURES:
            return None

        return _CroppedNative(cropped, expected) if has_expected_size else None

    def _read_native(self, image: object, languages: Sequence[str] | None, min_confidence: float,
                     max_words_per_line: int, level: str) -> list[Label]:
        native = image.picture if isinstance(image, _CroppedNative) else self._source
        if native is None:
            return []

        return self._tools.read(native, languages, min_confidence, max_words_per_line, level)


def _settings(configuration: Mapping[str, object]) -> RecognitionSettings:
    languages = configuration.get("languages")
    normalized_languages = (tuple(languages) if isinstance(languages, (list, tuple))
                            and all(isinstance(language, str) for language in languages) else None)
    min_confidence = configuration.get("min_confidence")
    if isinstance(min_confidence, bool) or not isinstance(min_confidence, (int, float)):
        min_confidence = DEFAULT_MIN_CONFIDENCE

    try:
        return RecognitionSettings(languages=normalized_languages, min_confidence=float(min_confidence),
                                   max_words_per_line=1, level=UI_LEVEL)
    except ValueError:
        return RecognitionSettings(languages=None, min_confidence=DEFAULT_MIN_CONFIDENCE,
                                   max_words_per_line=1, level=UI_LEVEL)


def _identity(snapshot: Snapshot, captured: LocalCapture, settings: RecognitionSettings,
              image_size: tuple[int, int]) -> Identity | None:
    binding = snapshot.binding
    if binding is None or binding.window is None or not ground.is_frame(captured.frame):
        return None

    x, y, width, height = (float(value) for value in captured.frame)
    document = binding.url if binding.page is not None else ""
    try:
        return Identity(pid=captured.pid, bundle=captured.bundle_id, window=str(captured.number),
                        document=document, frame=(x, y, width, height), image_size=image_size,
                        settings=settings)
    except ValueError:
        return None
