from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from benchmark.vision_scene import TruthLabel, score_visible_labels
from runtime.snapshot import Element


@dataclass(frozen=True)
class SceneCounts:
    expected: int
    known_in_ax: int
    matched: int
    missing: int
    unmatched: int
    wrong_position: int


def tally_scene(labels: Sequence[TruthLabel], frames: Sequence[Sequence[Element]]) -> SceneCounts:
    """Sum per-frame label scores over every measured frame."""
    scores = [score_visible_labels(labels, frame) for frame in frames]
    expected_per_frame = sum(1 for label in labels if not label.is_known_in_ax)
    known_per_frame = len(labels) - expected_per_frame

    return SceneCounts(
        expected=expected_per_frame * len(frames),
        known_in_ax=known_per_frame * len(frames),
        matched=sum(score.matched for score in scores),
        missing=sum(score.missing for score in scores),
        unmatched=sum(score.unmatched for score in scores),
        wrong_position=sum(score.wrong_position for score in scores),
    )
