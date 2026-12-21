from __future__ import annotations

from collections.abc import Callable
from time import perf_counter

from PIL import Image

from runtime.frames.encode import DEFAULT_THUMBNAIL_LONGEST_EDGE, grayscale_thumbnail
from runtime.frames.gate import ChangeGate
from runtime.frames.policy import policy_for
from runtime.frames.schema import FramePolicy

from .scenes import Case, cases

MILLISECONDS_PER_SECOND = 1000.0


def evaluate(score: Callable[[Image.Image, Image.Image], float]) -> list[dict[str, str | float | bool]]:
    """Score every synthetic pair once and report the change gate baseline."""
    policy = policy_for()
    return [_evaluate_case(case, score, policy) for case in cases()]


def _evaluate_case(
    case: Case,
    score: Callable[[Image.Image, Image.Image], float],
    policy: FramePolicy,
) -> dict[str, str | float | bool]:
    changed = _gate_changed(case, policy)
    started_at = perf_counter()
    probability = float(score(case.previous, case.current))
    elapsed_ms = (perf_counter() - started_at) * MILLISECONDS_PER_SECOND

    return {
        "name": case.name,
        "dialog": case.dialog,
        "probability": probability,
        "elapsed_ms": elapsed_ms,
        "changed": changed,
    }


def _gate_changed(case: Case, policy: FramePolicy) -> bool:
    gate = ChangeGate(policy, clock=_zero_seconds)
    previous = grayscale_thumbnail(case.previous, DEFAULT_THUMBNAIL_LONGEST_EDGE, 0.0)
    gate.decide(previous)
    current = grayscale_thumbnail(case.current, DEFAULT_THUMBNAIL_LONGEST_EDGE, 0.0)
    decision = gate.decide(current)

    return decision.should_keep and decision.changed_box is not None


def _zero_seconds() -> float:
    return 0.0
