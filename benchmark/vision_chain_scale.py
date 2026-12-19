from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from benchmark.vision_scene import Scene
from runtime.host.ocr_scale import TextGraphics, scale_for_text
from runtime.host.recognition import UI_LEVEL

Grab = Callable[[int], tuple[object, list[float]]]
GrabFactory = Callable[[Scene], Grab]
Allowed = Callable[[], bool]
Scaler = Callable[[object, list[float]], object]


class Reader(Protocol):
    def __call__(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                 max_words_per_line: int = 8,
                 level: str = UI_LEVEL) -> list[tuple[str, list[float]]]:
        """Read labels and boxes from one window image at a recognition level."""


@dataclass
class ReaderObservation:
    returned_label_count: int | None = None


@dataclass(frozen=True)
class ReadingCounts:
    readings_without_labels: int
    readings_with_labels_without_added_elements: int
    readings_with_added_elements: int


def observing_reader(reader: Reader, observation: ReaderObservation) -> Reader:
    """Return a reader that records how many labels the wrapped reader returned."""
    def observed(image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                 max_words_per_line: int = 8,
                 level: str = UI_LEVEL) -> list[tuple[str, list[float]]]:
        labels = reader(image, languages, min_confidence, max_words_per_line, level=level)
        observation.returned_label_count = len(labels)

        return labels

    return observed


def count_readings(reading_label_counts: Sequence[int | None], added_counts: Sequence[int]) -> ReadingCounts:
    """Classify measured runs by reader labels returned and elements added."""
    pairs = list(zip(reading_label_counts, added_counts, strict=True))
    without_labels = sum(1 for label_count, _ in pairs if not label_count)
    without_added = sum(1 for label_count, added in pairs if label_count and added == 0)
    with_added = sum(1 for label_count, added in pairs if label_count and added > 0)

    return ReadingCounts(without_labels, without_added, with_added)


def allow_looking() -> bool:
    """Allow reading an in-memory synthetic window without querying the screen."""
    return True


def deny_looking() -> bool:
    """Deny looking so the suppression path can be measured."""
    return False


def memory_grab_for(scene: Scene) -> Grab:
    """Return a grab that serves the scene image and frame that are already in memory."""
    frame = [float(value) for value in scene.frame]

    def grab(pid: int) -> tuple[object, list[float]]:
        return scene.image, list(frame)

    return grab


def scaler_for(scaler: Scaler | None, graphics: TextGraphics | None) -> Scaler:
    """Return the injected scaler or the production text scaler with optional graphics."""
    if scaler is not None:
        return scaler

    if graphics is None:
        return scale_for_text

    def scale_with_graphics(image: object, frame: list[float]) -> object:
        return scale_for_text(image, frame, graphics=graphics)

    return scale_with_graphics


def scale_grab_factory(grab_factory: GrabFactory, scaler: Scaler) -> GrabFactory:
    """Return a grab factory that scales each grabbed image before OCR reads it."""
    def factory(scene: Scene) -> Grab:
        return scaled_grab(grab_factory(scene), scaler)

    return factory


def scaled_grab(grab: Grab, scaler: Scaler) -> Grab:
    """Return a grab that scales the image and keeps the window frame."""
    def scaled(pid: int) -> tuple[object, list[float]]:
        image, frame = grab(pid)

        return scaler(image, frame), frame

    return scaled
