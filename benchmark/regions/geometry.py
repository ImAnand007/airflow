from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from benchmark.vision_scene import Scene

if TYPE_CHECKING:
    from .fixtures import Change

Label = tuple[str, list[float]]
Offset = tuple[float, float, float, float, int]
CENTER_TOLERANCE_IN_POINTS = 3.0


@dataclass(frozen=True)
class BoxedLabel:
    text: str
    frame: tuple[float, float, float, float]


@dataclass(frozen=True)
class Band:
    left: float
    top: float
    width: float
    height: float
    pixels: tuple[int, int, int, int]
    scale: int

    def contains(self, label: BoxedLabel) -> bool:
        """Return whether the label center lies inside the band."""
        center_x, center_y = _center_of(label)
        return (
            self.left <= center_x <= self.left + self.width
            and self.top <= center_y <= self.top + self.height
        )

    def crop_offset(self) -> Offset:
        """Return the pixel crop frame as a translation offset."""
        left, top, right, bottom = self.pixels
        return float(left), float(top), float(right - left), float(bottom - top), self.scale

    def point_frame(self) -> list[float]:
        """Return the band frame in screen points."""
        return [self.left, self.top, self.width, self.height]


@dataclass(frozen=True)
class ParityOutcome:
    has_text_parity: bool
    has_position_parity: bool
    missing_labels: int
    stale_labels: int
    mispositioned_labels: int
    old_text_retained: int
    max_center_error_points: float


def translate_labels(raw: Sequence[Label], scene: Scene, offset: Offset) -> list[BoxedLabel]:
    """Translate fraction boxes from an image offset into screen points."""
    window_left, window_top = scene.frame[0], scene.frame[1]
    image_left, image_top, image_width, image_height, scale = offset
    labels: list[BoxedLabel] = []
    for text, box in raw:
        fraction_left, fraction_top, fraction_width, fraction_height = box
        frame = (
            window_left + (image_left + fraction_left * image_width) / scale,
            window_top + (image_top + fraction_top * image_height) / scale,
            fraction_width * image_width / scale,
            fraction_height * image_height / scale,
        )
        labels.append(BoxedLabel(text, frame))

    return labels


def merge_labels(previous: Sequence[BoxedLabel], region: Sequence[BoxedLabel],
                 band: Band) -> list[BoxedLabel]:
    """Drop previous labels centered in the band and add the region reading."""
    kept = [label for label in previous if not band.contains(label)]
    return kept + list(region)


def evaluate_parity(whole: Sequence[BoxedLabel], incremental: Sequence[BoxedLabel],
                    change: Change) -> ParityOutcome:
    """Compare whole and incremental text and centers, counting stale and retained old labels."""
    whole_groups = _centers_by_text(whole)
    incremental_groups = _centers_by_text(incremental)
    center_errors = _group_center_errors(whole_groups, incremental_groups)
    missing_labels = _missing_count(whole_groups, incremental_groups)
    stale_labels = _missing_count(incremental_groups, whole_groups)
    mispositioned_labels = sum(1 for error in center_errors if error > CENTER_TOLERANCE_IN_POINTS)
    maximum_center_error = max(center_errors, default=0.0)
    old_text_retained = _excess_count(incremental_groups, whole_groups, change.old_text)

    return ParityOutcome(
        has_text_parity=missing_labels == 0 and stale_labels == 0,
        has_position_parity=mispositioned_labels == 0,
        missing_labels=missing_labels,
        stale_labels=stale_labels,
        mispositioned_labels=mispositioned_labels,
        old_text_retained=old_text_retained,
        max_center_error_points=round(maximum_center_error, 3),
    )


def _center_of(label: BoxedLabel) -> tuple[float, float]:
    left, top, width, height = label.frame
    return left + width / 2, top + height / 2


def _centers_by_text(labels: Sequence[BoxedLabel]) -> dict[str, list[tuple[float, float]]]:
    groups: dict[str, list[tuple[float, float]]] = {}
    for label in labels:
        groups.setdefault(label.text, []).append(_center_of(label))
    return groups


def _group_center_errors(whole_groups: dict[str, list[tuple[float, float]]],
                         incremental_groups: dict[str, list[tuple[float, float]]]) -> list[float]:
    errors: list[float] = []
    for text, whole_centers in whole_groups.items():
        incremental_centers = incremental_groups.get(text, [])
        errors.extend(_one_to_one_center_errors(whole_centers, incremental_centers))
    return errors


def _one_to_one_center_errors(whole_centers: Sequence[tuple[float, float]],
                              incremental_centers: Sequence[tuple[float, float]]) -> list[float]:
    remaining = sorted(incremental_centers)
    errors: list[float] = []
    for center in sorted(whole_centers):
        if not remaining:
            break
        error, index = min(
            (math.dist(center, candidate), index)
            for index, candidate in enumerate(remaining)
        )
        errors.append(error)
        remaining.pop(index)
    return errors


def _missing_count(expected_groups: dict[str, list[tuple[float, float]]],
                   actual_groups: dict[str, list[tuple[float, float]]]) -> int:
    return sum(
        max(0, len(expected_groups[text]) - len(actual_groups.get(text, [])))
        for text in expected_groups
    )


def _excess_count(incremental_groups: dict[str, list[tuple[float, float]]],
                  whole_groups: dict[str, list[tuple[float, float]]],
                  text: str) -> int:
    incremental_count = len(incremental_groups.get(text, []))
    whole_count = len(whole_groups.get(text, []))
    return max(0, incremental_count - whole_count)
