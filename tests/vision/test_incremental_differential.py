from __future__ import annotations

from collections.abc import Sequence
from itertools import product

import pytest
from PIL import Image

from runtime.host.levels import FAST_LEVEL, UI_LEVEL, Label
from runtime.incremental import IncrementalOcr, Identity, PixelBox, RecognitionSettings

SIZE = (200, 100)
BACKGROUND = (20, 20, 20)
SETTINGS = RecognitionSettings(languages=("en-US",), min_confidence=0.4, max_words_per_line=1, level=UI_LEVEL)
COLOR_BY_TEXT = {
    "Keep": (210, 40, 40),
    "Gone": (40, 210, 40),
    "Save": (40, 40, 210),
    "New": (210, 210, 40),
    "Old": (40, 210, 210),
    "Corner": (210, 40, 210),
    "Clip": (120, 60, 220),
    "Safe": (220, 120, 60),
    "password": (90, 220, 90),
}
CHANGED_PIXEL = (200, 200, 200)


def identity(**overrides: object) -> Identity:
    values: dict[str, object] = {
        "pid": 101,
        "bundle": "com.example.app",
        "window": "Main",
        "document": "doc-1",
        "frame": (0.0, 0.0, 200.0, 100.0),
        "image_size": SIZE,
        "settings": SETTINGS,
    }
    values.update(overrides)

    return Identity(**values)


def paint(markers: Sequence[tuple[str, PixelBox]], size: tuple[int, int] = SIZE) -> Image.Image:
    picture = Image.new("RGB", size, BACKGROUND)
    for text, box in markers:
        picture.paste(COLOR_BY_TEXT[text], box)

    return picture


def _include(bounds: dict[tuple[int, int, int], list[int]], color: tuple[int, int, int],
             x: int, y: int) -> None:
    if color not in bounds:
        bounds[color] = [x, y, x + 1, y + 1]
        return

    box = bounds[color]
    box[0] = min(box[0], x)
    box[1] = min(box[1], y)
    box[2] = max(box[2], x + 1)
    box[3] = max(box[3], y + 1)


class MarkerReader:
    def __init__(self) -> None:
        self.calls: list[tuple[int, int]] = []
        self._text_by_color = {color: text for text, color in COLOR_BY_TEXT.items()}

    def __call__(self, picture: Image.Image, languages: Sequence[str] | None = None,
                 min_confidence: float = 0.4, max_words_per_line: int = 8,
                 level: str = UI_LEVEL) -> list[Label]:
        self.calls.append(picture.size)
        width, height = picture.size
        pixel_access = picture.load()
        bounds: dict[tuple[int, int, int], list[int]] = {}
        for x, y in product(range(width), range(height)):
            color = pixel_access[x, y]
            if color in self._text_by_color:
                _include(bounds, color, x, y)

        labels = [
            (self._text_by_color[color],
             [box[0] / width, box[1] / height, (box[2] - box[0]) / width, (box[3] - box[1]) / height])
            for color, box in bounds.items()
        ]
        labels.sort(key=lambda label: (label[1][1], label[1][0]))

        return labels


class FakePixels:
    def __init__(self, *images: Image.Image) -> None:
        self.images = list(images)

    def __call__(self, captured: object) -> Image.Image | None:
        return self.images.pop(0)


class RecordingCrop:
    def __init__(self) -> None:
        self.requests: list[tuple[tuple[int, int], PixelBox]] = []

    def __call__(self, picture: Image.Image, box: PixelBox) -> Image.Image:
        self.requests.append((picture.size, box))
        return picture.crop(box)


def engine_for(images: Sequence[Image.Image], reader: MarkerReader) -> tuple[IncrementalOcr, RecordingCrop]:
    crop = RecordingCrop()

    return IncrementalOcr(FakePixels(*images), crop, reader), crop


def assert_matches_reference(actual: list[Label], picture: Image.Image) -> None:
    expected = MarkerReader()(picture)
    expected_boxes = {text: box for text, box in expected}

    assert sorted(text for text, _ in actual) == sorted(expected_boxes)
    assert len(actual) == len(expected_boxes)
    for text, box in actual:
        assert box == pytest.approx(expected_boxes[text], abs=1e-9)


def test_unchanged_frame_matches_full_reference_without_rereading() -> None:
    picture = paint([("Keep", (60, 30, 100, 50)), ("Save", (120, 60, 150, 80))])
    reader = MarkerReader()
    engine, crop = engine_for([picture, picture.copy()], reader)

    first = engine.read(identity(), object())
    second = engine.read(identity(), object())

    assert_matches_reference(first, picture)
    assert_matches_reference(second, picture)
    assert reader.calls == [SIZE]
    assert crop.requests == []


def test_localized_change_matches_full_reference_and_merges_untouched_labels() -> None:
    first = paint([("Keep", (150, 70, 180, 88)), ("Gone", (40, 40, 56, 52))])
    second = paint([("Keep", (150, 70, 180, 88)), ("Save", (36, 44, 58, 60))])
    reader = MarkerReader()
    engine, crop = engine_for([first, second], reader)

    engine.read(identity(), object())
    merged = engine.read(identity(), object())

    assert crop.requests == [(SIZE, (8, 8, 88, 88))]
    assert reader.calls == [SIZE, (80, 80)]
    assert_matches_reference(merged, second)


@pytest.mark.parametrize(("corner_box", "keep_box", "expected_crop"), [
    ((0, 0, 12, 8), (150, 70, 180, 88), (0, 0, 56, 56)),
    ((188, 92, 200, 100), (10, 10, 40, 24), (136, 40, 200, 100)),
])
def test_edge_change_clips_padding_and_matches_full_reference(
        corner_box: PixelBox, keep_box: PixelBox, expected_crop: PixelBox) -> None:
    first = paint([("Keep", keep_box)])
    second = paint([("Keep", keep_box), ("Corner", corner_box)])
    reader = MarkerReader()
    engine, crop = engine_for([first, second], reader)

    engine.read(identity(), object())
    labels = engine.read(identity(), object())

    crop_size = (expected_crop[2] - expected_crop[0], expected_crop[3] - expected_crop[1])
    assert crop.requests == [(SIZE, expected_crop)]
    assert reader.calls == [SIZE, crop_size]
    assert_matches_reference(labels, second)


def test_cached_label_crossing_crop_edge_falls_back_to_full_reference() -> None:
    first = paint([("Clip", (80, 70, 100, 82)), ("Keep", (150, 70, 180, 88))])
    second = paint([("Clip", (80, 70, 100, 82)), ("Keep", (150, 70, 180, 88)),
                    ("Save", (36, 44, 58, 60))])
    reader = MarkerReader()
    engine, crop = engine_for([first, second], reader)

    engine.read(identity(), object())
    labels = engine.read(identity(), object())

    assert crop.requests == []
    assert reader.calls == [SIZE, SIZE]
    assert_matches_reference(labels, second)


def test_fresh_label_touching_interior_crop_edge_falls_back_to_full_reference() -> None:
    first = paint([("Clip", (80, 40, 88, 55)), ("Keep", (150, 70, 180, 88))])
    second = first.copy()
    second.putpixel((40, 40), CHANGED_PIXEL)
    reader = MarkerReader()
    engine, crop = engine_for([first, second], reader)

    engine.read(identity(), object())
    labels = engine.read(identity(), object())

    assert crop.requests == [(SIZE, (8, 8, 88, 88))]
    assert reader.calls == [SIZE, (80, 80), SIZE]
    assert_matches_reference(labels, second)


def test_far_apart_changes_fall_back_to_full_reference() -> None:
    first = paint([("Keep", (60, 30, 100, 50))])
    second = first.copy()
    second.putpixel((1, 1), CHANGED_PIXEL)
    second.putpixel((198, 98), CHANGED_PIXEL)
    reader = MarkerReader()
    engine, crop = engine_for([first, second], reader)

    engine.read(identity(), object())
    labels = engine.read(identity(), object())

    assert crop.requests == []
    assert reader.calls == [SIZE, SIZE]
    assert_matches_reference(labels, second)


@pytest.mark.parametrize("change", [
    {"pid": 202}, {"bundle": "com.other.app"}, {"window": "Other"}, {"document": "doc-2"},
    {"frame": (1.0, 0.0, 200.0, 100.0)},
    {"settings": RecognitionSettings(languages=("es-ES",), min_confidence=0.5,
                                     max_words_per_line=2, level=FAST_LEVEL)},
])
def test_identity_change_reads_full_frame_over_localized_change(change: dict[str, object]) -> None:
    first = paint([("Old", (40, 40, 60, 52))])
    second = paint([("New", (40, 40, 60, 52))])
    reader = MarkerReader()
    engine, crop = engine_for([first, second], reader)

    engine.read(identity(), object())
    labels = engine.read(identity(**change), object())

    assert crop.requests == []
    assert reader.calls == [SIZE, SIZE]
    assert_matches_reference(labels, second)


def test_returning_to_previous_identity_does_not_reuse_stale_labels() -> None:
    picture = paint([("Keep", (40, 40, 60, 52))])
    reader = MarkerReader()
    engine, crop = engine_for([picture, picture.copy(), picture.copy()], reader)

    engine.read(identity(), object())
    engine.read(identity(pid=202), object())
    labels = engine.read(identity(), object())

    assert crop.requests == []
    assert reader.calls == [SIZE, SIZE, SIZE]
    assert_matches_reference(labels, picture)


def test_sensitive_partial_result_clears_cache_and_next_read_matches_full_reference() -> None:
    first = paint([("Safe", (150, 70, 180, 88))])
    second = paint([("Safe", (150, 70, 180, 88)), ("password", (40, 40, 60, 52))])
    reader = MarkerReader()
    engine, crop = engine_for([first, second, second.copy()], reader)

    engine.read(identity(), object())
    sensitive = engine.read(identity(), object())
    later = engine.read(identity(), object())

    assert crop.requests == [(SIZE, (8, 8, 88, 88))]
    assert reader.calls == [SIZE, (80, 80), SIZE]
    assert_matches_reference(sensitive, second)
    assert_matches_reference(later, second)
