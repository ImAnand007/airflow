from __future__ import annotations

from collections.abc import Sequence

import pytest
from PIL import Image

from runtime.host.levels import FAST_LEVEL, UI_LEVEL, Label
from runtime.incremental import IncrementalOcr, Identity, RecognitionSettings

SIZE = (200, 100)
SETTINGS = RecognitionSettings(languages=("en-US",), min_confidence=0.4, max_words_per_line=1, level=UI_LEVEL)


def identity(**overrides: object) -> Identity:
    values = {"pid": 101, "bundle": "com.example.app", "window": "Main", "document": "doc-1",
              "frame": (0.0, 0.0, 200.0, 100.0), "image_size": SIZE, "settings": SETTINGS}
    values.update(overrides)

    return Identity(**values)


def image(color: tuple[int, int, int] = (10, 20, 30), size: tuple[int, int] = SIZE) -> Image.Image:
    return Image.new("RGB", size, color)


def changed_image() -> Image.Image:
    picture = image()
    picture.putpixel((40, 40), (11, 20, 30))

    return picture


def texts(labels: Sequence[Label]) -> list[str]:
    return [text for text, _ in labels]


def warmed_engine(pixels: FakePixels, reader: FakeReader, crop: FakeCrop | None = None) -> IncrementalOcr:
    engine = IncrementalOcr(pixels, crop or FakeCrop(), reader)
    engine.read(identity(), object())

    return engine


class FakePixels:
    def __init__(self, *images: Image.Image | None) -> None:
        self.images = list(images)

    def __call__(self, captured: object) -> Image.Image | None:
        return self.images.pop(0)


class FakeCrop:
    def __init__(self, should_fail: bool = False, wrong_size: bool = False) -> None:
        self.should_fail = should_fail
        self.wrong_size = wrong_size
        self.requests: list[tuple[Image.Image, tuple[int, int, int, int]]] = []

    def __call__(self, picture: Image.Image, box: tuple[int, int, int, int]) -> Image.Image | None:
        self.requests.append((picture, box))
        if self.should_fail:
            return None

        cropped = picture.crop(box)
        return image(size=(10, 10)) if self.wrong_size else cropped


class FakeReader:
    def __init__(self, *results: list[Label]) -> None:
        self.results = list(results)
        self.calls: list[tuple[tuple[int, int], str, tuple[object, ...]]] = []

    def __call__(self, picture: Image.Image, languages: Sequence[str] | None = None,
                 min_confidence: float = 0.4, max_words_per_line: int = 8, level: str = UI_LEVEL) -> list[Label]:
        settings = (languages, min_confidence, max_words_per_line, level)
        self.calls.append((picture.size, picture.mode, settings))

        return self.results.pop(0) if self.results else []


def test_unchanged_frame_reuses_cached_labels_without_reading_again() -> None:
    picture = image()
    labels = [("Keep", [0.0, 0.0, 1.0000001, 1.0])]
    reader = FakeReader(labels)
    crop = FakeCrop()
    engine = warmed_engine(FakePixels(picture, picture.copy()), reader, crop)

    second = engine.read(identity(), object())

    assert second == labels
    assert second is not labels
    assert len(reader.calls) == 1
    assert crop.requests == []


def test_localized_change_reads_padded_crop_and_deletes_vanished_label() -> None:
    first, second = image(), changed_image()
    reader = FakeReader(
        [("Keep", [0.8, 0.8, 0.1, 0.1]), ("Gone", [0.1, 0.1, 0.1, 0.1])],
        [("Save", [0.25, 0.25, 0.25, 0.125])],
    )
    crop = FakeCrop()
    engine = warmed_engine(FakePixels(first, second), reader, crop)

    merged = engine.read(identity(), object())

    assert crop.requests == [(second, (8, 8, 88, 88))]
    assert len(reader.calls) == 2
    assert reader.calls[0][2] == reader.calls[1][2] == (("en-US",), 0.4, 1, UI_LEVEL)
    assert reader.calls[1][0] == (80, 80)
    assert texts(merged) == ["Keep", "Save"]
    assert merged[0][1] == [0.8, 0.8, 0.1, 0.1]
    assert merged[1][1] == pytest.approx([0.14, 0.28, 0.1, 0.1])


def test_large_change_falls_back_to_full_read_and_removes_vanished_labels() -> None:
    reader = FakeReader([("Old", [0.1, 0.1, 0.2, 0.1])], [("New", [0.5, 0.5, 0.2, 0.1])])
    crop = FakeCrop()
    engine = warmed_engine(FakePixels(image(), image((200, 200, 200))), reader, crop)

    labels = engine.read(identity(), object())

    assert crop.requests == []
    assert texts(labels) == ["New"]
    assert reader.calls[1][0] == SIZE


def test_label_crossing_crop_boundary_falls_back_to_full_read() -> None:
    reader = FakeReader([("Crossing", [0.4, 0.5, 0.2, 0.1])], [("Fresh", [0.1, 0.1, 0.2, 0.1])])
    crop = FakeCrop()
    engine = warmed_engine(FakePixels(image(), changed_image()), reader, crop)

    labels = engine.read(identity(), object())

    assert crop.requests == []
    assert texts(labels) == ["Fresh"]
    assert reader.calls[1][0] == SIZE


def test_crop_label_touching_interior_crop_edge_falls_back_to_full_read() -> None:
    reader = FakeReader([], [("Clipped", [0.0, 0.4, 0.2, 0.1])], [("Full", [0.5, 0.5, 0.2, 0.1])])
    crop = FakeCrop()
    engine = warmed_engine(FakePixels(image(), changed_image()), reader, crop)

    labels = engine.read(identity(), object())

    assert len(crop.requests) == 1
    assert len(reader.calls) == 3
    assert texts(labels) == ["Full"]
    assert reader.calls[2][0] == SIZE


@pytest.mark.parametrize("failure", ["unavailable", "wrong_size"])
def test_crop_failure_falls_back_to_full_read(failure: str) -> None:
    reader = FakeReader([], [("Full", [0.5, 0.5, 0.2, 0.1])])
    crop = FakeCrop(should_fail=failure == "unavailable", wrong_size=failure == "wrong_size")
    engine = warmed_engine(FakePixels(image(), changed_image()), reader, crop)

    labels = engine.read(identity(), object())

    assert len(crop.requests) == 1
    assert texts(labels) == ["Full"]
    assert reader.calls[1][0] == SIZE


def test_sensitive_reading_is_returned_but_clears_the_cache() -> None:
    reader = FakeReader([("Safe", [0.8, 0.8, 0.1, 0.1])],
                        [("password", [0.25, 0.25, 0.3, 0.1])],
                        [("Again", [0.1, 0.1, 0.2, 0.1])])
    engine = warmed_engine(FakePixels(image(), changed_image(), changed_image()), reader)

    sensitive = engine.read(identity(), object())
    assert texts(sensitive) == ["Safe", "password"]

    later = engine.read(identity(), object())
    assert texts(later) == ["Again"]
    assert len(reader.calls) == 3
    assert reader.calls[2][0] == SIZE


def test_sensitive_full_reading_is_not_cached() -> None:
    reader = FakeReader([("password", [0.1, 0.1, 0.2, 0.1])], [("password", [0.1, 0.1, 0.2, 0.1])])
    engine = IncrementalOcr(FakePixels(image(), image()), FakeCrop(), reader)

    assert texts(engine.read(identity(), object())) == ["password"]
    engine.read(identity(), object())

    assert len(reader.calls) == 2


@pytest.mark.parametrize("box", [
    [0.0, 0.0, 0.0, 0.1], [0.0, 0.0, 10**400, 0.1], [0.0, 0.0, float("nan"), 0.1],
    [0.0, 0.0, 0.2, float("inf")], [-0.01, 0.0, 0.2, 0.1], [0.0, -0.01, 0.2, 0.1],
    [0.9, 0.0, 0.2, 0.1], [0.0, 0.9, 0.2, 0.2],
])
def test_malformed_label_geometry_is_dropped_and_not_cached(box: list[float]) -> None:
    reader = FakeReader([("bad", box)], [("Fresh", [0.1, 0.1, 0.2, 0.1])])
    engine = IncrementalOcr(FakePixels(image(), image()), FakeCrop(), reader)

    assert engine.read(identity(), object()) == []
    assert texts(engine.read(identity(), object())) == ["Fresh"]
    assert len(reader.calls) == 2


def test_malformed_partial_reading_falls_back_to_full_read() -> None:
    reader = FakeReader([("Keep", [0.8, 0.8, 0.1, 0.1])],
                        [("Broken", [0.0, 0.0, 10**400, 0.1])],
                        [("Fresh", [0.1, 0.1, 0.2, 0.1])])
    crop = FakeCrop()
    engine = warmed_engine(FakePixels(image(), changed_image(), changed_image()), reader, crop)

    labels = engine.read(identity(), object())

    assert len(crop.requests) == 1
    assert [call[0] for call in reader.calls] == [SIZE, (80, 80), SIZE]
    assert texts(labels) == ["Fresh"]
    assert texts(engine.read(identity(), object())) == ["Fresh"]


@pytest.mark.parametrize("change", [
    {"pid": 202}, {"bundle": "com.other.app"}, {"window": "Other"}, {"document": "doc-2"},
    {"frame": (1.0, 0.0, 200.0, 100.0)},
    {"settings": RecognitionSettings(languages=("es-ES",), min_confidence=0.5, max_words_per_line=2, level=FAST_LEVEL)},
])
def test_identity_change_forces_a_full_read(change: dict[str, object]) -> None:
    picture = image()
    reader = FakeReader([("First", [0.1, 0.1, 0.2, 0.1])], [("Second", [0.2, 0.2, 0.2, 0.1])])
    engine = warmed_engine(FakePixels(picture, picture.copy()), reader)

    labels = engine.read(identity(**change), object())

    assert texts(labels) == ["Second"]
    assert reader.calls[1][0] == SIZE


def test_image_size_change_forces_a_full_read() -> None:
    reader = FakeReader([("First", [0.1, 0.1, 0.2, 0.1])], [("Second", [0.2, 0.2, 0.2, 0.1])])
    engine = warmed_engine(FakePixels(image(), image(size=(100, 50))), reader)

    labels = engine.read(identity(image_size=(100, 50)), object())

    assert texts(labels) == ["Second"]
    assert reader.calls[1][0] == (100, 50)


def test_clear_drops_cached_frame_and_labels() -> None:
    reader = FakeReader([("First", [0.1, 0.1, 0.2, 0.1])], [("Second", [0.2, 0.2, 0.2, 0.1])])
    engine = warmed_engine(FakePixels(image(), image()), reader)

    engine.clear()
    labels = engine.read(identity(), object())

    assert texts(labels) == ["Second"]
    assert len(reader.calls) == 2


def test_missing_image_clears_cache_and_returns_no_labels() -> None:
    reader = FakeReader([("First", [0.1, 0.1, 0.2, 0.1])], [("Second", [0.2, 0.2, 0.2, 0.1])])
    engine = warmed_engine(FakePixels(image(), None, image()), reader)

    assert engine.read(identity(), object()) == []
    assert texts(engine.read(identity(), object())) == ["Second"]
    assert len(reader.calls) == 2


def test_non_rgb_pixels_are_normalized_to_rgb_before_reading() -> None:
    reader = FakeReader([("Text", [0.1, 0.1, 0.2, 0.1])])

    warmed_engine(FakePixels(Image.new("L", SIZE, 128)), reader)

    assert reader.calls[0][1] == "RGB"


def test_image_size_mismatch_with_identity_raises() -> None:
    engine = IncrementalOcr(FakePixels(image(size=(100, 50))), FakeCrop(), FakeReader())

    with pytest.raises(ValueError):
        engine.read(identity(), object())


@pytest.mark.parametrize("overrides", [
    {"pid": 0}, {"pid": True}, {"bundle": ""}, {"window": 5}, {"document": None}, {"settings": "ui"},
    {"frame": (0.0, 0.0, 0.0, 100.0)}, {"frame": (0.0, 0.0, float("nan"), 100.0)}, {"image_size": (0, 100)},
    {"frame": (0.0, 0.0, 10**400, 100.0)}, {"frame": (0.0, 0.0, float("inf"), 100.0)},
])
def test_invalid_identity_is_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        identity(**overrides)


@pytest.mark.parametrize("overrides", [
    {"languages": ["en-US"]}, {"languages": ("",)}, {"min_confidence": 1.5}, {"min_confidence": float("nan")},
    {"min_confidence": 10**400}, {"max_words_per_line": 0}, {"level": "bogus"},
])
def test_invalid_recognition_settings_are_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        RecognitionSettings(**overrides)
