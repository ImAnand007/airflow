from __future__ import annotations

from dataclasses import dataclass, replace

from .schema import JudgeError

DEFAULT_TIMEOUT_MS = 400.0
DEFAULT_DONE_TIMEOUT_MS = 2500.0
DEFAULT_DONE_THRESHOLD = 0.7
DEFAULT_NOT_DONE_THRESHOLD = 0.3
DEFAULT_EARLY_DONE_THRESHOLD = 0.9
DEFAULT_REPLAN_THRESHOLD = 0.6
DEFAULT_ADDRESSED_THRESHOLD = 0.5
DEFAULT_OUTCOME_THRESHOLD = 0.5
MINIMUM_TIMEOUT_MS = 50.0


@dataclass(frozen=True)
class JudgeSettings:
    enabled: bool = True
    timeout_ms: float = DEFAULT_TIMEOUT_MS
    done_timeout_ms: float = DEFAULT_DONE_TIMEOUT_MS
    done_threshold: float = DEFAULT_DONE_THRESHOLD
    not_done_threshold: float = DEFAULT_NOT_DONE_THRESHOLD
    early_done_threshold: float = DEFAULT_EARLY_DONE_THRESHOLD
    replan_threshold: float = DEFAULT_REPLAN_THRESHOLD
    addressed_threshold: float = DEFAULT_ADDRESSED_THRESHOLD
    outcome_threshold: float = DEFAULT_OUTCOME_THRESHOLD
    model: str = ""


def load(block: object) -> JudgeSettings:
    """Validate the `judge:` block of data/fast.yaml into typed settings.

    Raises:
        JudgeError: When the block or one of its values has the wrong type or range.
    """
    if block is None:
        return JudgeSettings()
    if not isinstance(block, dict):
        raise JudgeError("the judge settings must be a mapping")

    return JudgeSettings(
        enabled=_boolean(block, "enabled", True),
        timeout_ms=_milliseconds(block, "timeout_ms", DEFAULT_TIMEOUT_MS),
        done_timeout_ms=_milliseconds(block, "done_timeout_ms", DEFAULT_DONE_TIMEOUT_MS),
        done_threshold=_fraction(block, "done_threshold", DEFAULT_DONE_THRESHOLD),
        not_done_threshold=_fraction(block, "not_done_threshold", DEFAULT_NOT_DONE_THRESHOLD),
        early_done_threshold=_fraction(block, "early_done_threshold", DEFAULT_EARLY_DONE_THRESHOLD),
        replan_threshold=_fraction(block, "replan_threshold", DEFAULT_REPLAN_THRESHOLD),
        addressed_threshold=_fraction(block, "addressed_threshold", DEFAULT_ADDRESSED_THRESHOLD),
        outcome_threshold=_fraction(block, "outcome_threshold", DEFAULT_OUTCOME_THRESHOLD),
        model=_text(block, "model", ""),
    )


def current() -> JudgeSettings:
    """The judge settings of data/fast.yaml, with the person's saved choice on top."""
    from .. import preferences
    from ..fast import config

    settings = load(config().get("judge"))

    return replace(settings, enabled=preferences.judge(settings.enabled),
                   model=preferences.judge_model(settings.model))


def _boolean(block: dict, key: str, fallback: bool) -> bool:
    value = block.get(key, fallback)
    if not isinstance(value, bool):
        raise JudgeError(f"judge.{key} must be true or false")

    return value


def _number(block: dict, key: str, fallback: float) -> float:
    value = block.get(key, fallback)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise JudgeError(f"judge.{key} must be a number")

    return float(value)


def _fraction(block: dict, key: str, fallback: float) -> float:
    number = _number(block, key, fallback)
    if not 0.0 <= number <= 1.0:
        raise JudgeError(f"judge.{key} must be between 0 and 1")

    return number


def _milliseconds(block: dict, key: str, fallback: float) -> float:
    number = _number(block, key, fallback)
    if number < MINIMUM_TIMEOUT_MS:
        raise JudgeError(f"judge.{key} must be at least {MINIMUM_TIMEOUT_MS}")

    return number


def _text(block: dict, key: str, fallback: str) -> str:
    value = block.get(key, fallback)
    if not isinstance(value, str):
        raise JudgeError(f"judge.{key} must be text")

    return value
