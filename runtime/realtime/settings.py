from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

PATH = Path(__file__).resolve().parents[2] / "data" / "prompts" / "realtime.yaml"

DEFAULT_MAXIMUM_LINES_PER_CALL = 12
DEFAULT_MINIMUM_LABEL_SIMILARITY = 0.6
DEFAULT_PICTURE_MINIMUM_GAP_SECONDS = 1.0
DEFAULT_JUDGE_TIMEOUT_SECONDS = 3.0


@lru_cache(maxsize=1)
def document() -> dict[str, object]:
    """The realtime tool table and limits (data/prompts/realtime.yaml), read once."""
    with open(PATH, encoding="utf-8") as stream:
        loaded = yaml.safe_load(stream) or {}
    if not isinstance(loaded, dict):
        raise ValueError(f"invalid realtime settings in {PATH}")
    return loaded


def _section(name: str) -> dict[str, object]:
    section = document().get(name)
    return section if isinstance(section, dict) else {}


def _limit(name: str, fallback: float) -> float:
    """One named tunable of the realtime limits, or the shipped fallback."""
    value = _section("limits").get(name)
    return fallback if value is None else float(value)


def maximum_lines_per_call() -> int:
    """How many action lines one act or mark call may run."""
    return int(_limit("maximum_lines_per_call", DEFAULT_MAXIMUM_LINES_PER_CALL))


def minimum_label_similarity() -> float:
    """How close a described label must be to an element's label to match it."""
    return _limit("minimum_label_similarity", DEFAULT_MINIMUM_LABEL_SIMILARITY)


def picture_minimum_gap_seconds() -> float:
    """How often a changed window may be sent to the live model, at most once per second."""
    return _limit("picture_minimum_gap_seconds", DEFAULT_PICTURE_MINIMUM_GAP_SECONDS)


def judge_timeout_seconds() -> float:
    """How long the judge is given to answer one question."""
    return _limit("judge_timeout_seconds", DEFAULT_JUDGE_TIMEOUT_SECONDS)


def result(name: str, **values: object) -> str:
    """One short result or message a tool answers with, from the realtime data."""
    value = _section("results").get(name)
    text = str(value) if value is not None else name
    if values:
        return text.format(**values)
    return text


def with_detail(name: str, detail: str) -> str:
    """A result string with its detail after a colon, or alone when the detail is empty."""
    label = result(name)
    if detail:
        return f"{label}: {detail}"
    return label
