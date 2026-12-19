from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

from ..metrics import database
from .policy import MODELS

CATEGORIES = frozenset({"complex", "visual", "recovery"})
ALLOWED_MODELS = frozenset((
    *MODELS["key"],
    "openai/gpt-6.1-terra",
    "anthropic/claude-sonnet-5",
    "deepseek/deepseek-v4-pro",
))

_HISTORY_LIMIT = 100
_MINIMUM_SAMPLES = 5
_SUCCESS_MARGIN = 0.1
_COST_MARGIN = 0.1
_LATENCY_MARGIN = 0.1
_EPSILON = 1e-9
_MAXIMUM_SQLITE_INTEGER = 2**63 - 1
_INVALID_COST = "cost_usd must be a non-negative finite number or None"

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS route_outcomes (
    at REAL NOT NULL,
    category TEXT NOT NULL,
    model TEXT NOT NULL,
    success INTEGER NOT NULL,
    duration_ms INTEGER NOT NULL,
    cost_usd REAL
)
"""

_INSERT = """
INSERT INTO route_outcomes (at, category, model, success, duration_ms, cost_usd)
VALUES (?, ?, ?, ?, ?, ?)
"""

_PRUNE = """
DELETE FROM route_outcomes
WHERE category = ? AND model = ?
  AND rowid NOT IN (
      SELECT rowid FROM route_outcomes
      WHERE category = ? AND model = ?
      ORDER BY at DESC, rowid DESC
      LIMIT ?
  )
"""

_SUMMARY = """
SELECT model, COUNT(*), SUM(success), AVG(duration_ms), AVG(cost_usd), COUNT(cost_usd)
FROM (
    SELECT model, success, duration_ms, cost_usd,
           ROW_NUMBER() OVER (PARTITION BY model ORDER BY at DESC, rowid DESC) AS position
    FROM route_outcomes
    WHERE category = ?
) WHERE position <= ?
GROUP BY model
HAVING COUNT(*) >= ?
   AND SUM(CASE WHEN typeof(success) = 'integer' AND success IN (0, 1)
                THEN 0 ELSE 1 END) = 0
   AND SUM(CASE WHEN typeof(duration_ms) = 'integer' AND duration_ms >= 0
                THEN 0 ELSE 1 END) = 0
   AND SUM(CASE WHEN cost_usd IS NULL OR (
                    typeof(cost_usd) IN ('integer', 'real') AND cost_usd >= 0
                ) THEN 0 ELSE 1 END) = 0
"""


@dataclass(frozen=True)
class Outcome:
    category: str
    model: str
    success: bool
    duration_ms: int
    cost_usd: float | None

    def __post_init__(self) -> None:
        _validate_category(self.category)
        if not isinstance(self.model, str) or self.model not in ALLOWED_MODELS:
            raise ValueError("model is not allowed")
        if not isinstance(self.success, bool):
            raise ValueError("success must be a boolean")
        if not _is_non_negative_sqlite_integer(self.duration_ms):
            raise ValueError("duration_ms must be a non-negative integer")
        _validate_cost(self.cost_usd)


@dataclass(frozen=True)
class _Summary:
    success_rate: float
    average_cost_usd: float | None
    average_duration_ms: float


def record(path: Path, outcome: Outcome) -> None:
    """Persist a verified route outcome in the shared metrics database."""
    if not isinstance(outcome, Outcome):
        raise TypeError("outcome must be an Outcome")

    if not path.exists():
        return

    try:
        database.prepare_storage(path)
        with database.connection(path) as connection, connection:
            if not database.is_enabled_in(connection):
                return

            connection.execute(_CREATE_TABLE)
            connection.execute(_INSERT, (
                time.time(), outcome.category, outcome.model, int(outcome.success),
                outcome.duration_ms, outcome.cost_usd,
            ))
            connection.execute(_PRUNE, (
                outcome.category, outcome.model, outcome.category, outcome.model, _HISTORY_LIMIT,
            ))
    except (OSError, sqlite3.Error):
        return


def preferred(path: Path, category: str, candidates: tuple[str, ...]) -> str:
    """Choose a candidate from local verified outcomes, defaulting to the first."""
    _validate_category(category)
    if not candidates:
        raise ValueError("candidates must not be empty")

    baseline = candidates[0]
    if not isinstance(baseline, str) or baseline not in ALLOWED_MODELS:
        raise ValueError("baseline model is not allowed")

    if not path.exists():
        return baseline

    summaries = _read_summaries(path, category)

    if baseline not in summaries:
        return baseline

    return _choose_preferred(candidates, summaries)


def _validate_category(category: str) -> None:
    if not isinstance(category, str) or category not in CATEGORIES:
        raise ValueError("unknown outcome category")


def _is_non_negative_sqlite_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= _MAXIMUM_SQLITE_INTEGER


def _validate_cost(cost_usd: float | None) -> None:
    if cost_usd is None:
        return

    if isinstance(cost_usd, bool) or not isinstance(cost_usd, (int, float)):
        raise ValueError(_INVALID_COST)
    if isinstance(cost_usd, int) and not 0 <= cost_usd <= _MAXIMUM_SQLITE_INTEGER:
        raise ValueError(_INVALID_COST)
    if not isfinite(cost_usd) or cost_usd < 0:
        raise ValueError(_INVALID_COST)


def _read_summaries(path: Path, category: str) -> dict[str, _Summary]:
    try:
        with database.connection(path) as connection:
            if not database.is_enabled_in(connection):
                return {}
            if not database.has_table(connection, "route_outcomes"):
                return {}

            rows = connection.execute(_SUMMARY, (category, _HISTORY_LIMIT, _MINIMUM_SAMPLES)).fetchall()
    except (OSError, sqlite3.Error):
        return {}

    summaries: dict[str, _Summary] = {}
    for row in rows:
        parsed = _parse_summary(row)
        if parsed is None:
            continue
        model, summary = parsed
        summaries[model] = summary

    return summaries


def _parse_summary(row: tuple[object, ...]) -> tuple[str, _Summary] | None:
    model, sample_count, success_count, duration_ms, cost_usd, cost_samples = row
    if not isinstance(model, str) or model not in ALLOWED_MODELS:
        return None
    if not _is_count(sample_count) or sample_count < _MINIMUM_SAMPLES:
        return None
    if not _is_count(success_count) or success_count > sample_count:
        return None
    if not _is_count(cost_samples) or cost_samples > sample_count:
        return None
    if not _is_finite_non_negative(duration_ms):
        return None
    if cost_samples == 0 and cost_usd is not None:
        return None
    if cost_samples > 0 and not _is_finite_non_negative(cost_usd):
        return None

    average_cost_usd = float(cost_usd) if cost_samples == sample_count else None

    return model, _Summary(
        success_count / sample_count,
        average_cost_usd,
        float(duration_ms),
    )


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_finite_non_negative(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False

    return isfinite(value) and value >= 0


def _choose_preferred(candidates: tuple[str, ...], summaries: dict[str, _Summary]) -> str:
    baseline = candidates[0]
    reliable = [model for model in candidates if model in summaries]
    highest_success = max(summaries[model].success_rate for model in reliable)

    if _is_materially_lower(summaries[baseline].success_rate, highest_success):
        leaders = [
            model for model in reliable
            if not _is_materially_lower(summaries[model].success_rate, highest_success)
        ]
        return _best_cost_latency(leaders, summaries)

    challengers = [
        model for model in reliable
        if model != baseline and not _is_materially_lower(summaries[model].success_rate,
                                                         summaries[baseline].success_rate)
    ]
    winners = [model for model in challengers if _beats_baseline(summaries[model], summaries[baseline])]

    if not winners:
        return baseline

    return _best_cost_latency(winners, summaries)


def _is_materially_lower(candidate_rate: float, reference_rate: float) -> bool:
    return reference_rate - candidate_rate >= _SUCCESS_MARGIN - _EPSILON


def _best_cost_latency(models: list[str], summaries: dict[str, _Summary]) -> str:
    return min(models, key=lambda model: (
        summaries[model].average_cost_usd is None,
        summaries[model].average_cost_usd or 0.0,
        summaries[model].average_duration_ms,
    ))


def _beats_baseline(challenger: _Summary, baseline: _Summary) -> bool:
    if _is_meaningfully_cheaper(challenger.average_cost_usd, baseline.average_cost_usd):
        return True
    if _is_meaningfully_costlier(challenger.average_cost_usd, baseline.average_cost_usd):
        return False

    return _is_meaningfully_faster(challenger.average_duration_ms, baseline.average_duration_ms)


def _is_meaningfully_cheaper(challenger_cost: float | None, baseline_cost: float | None) -> bool:
    if challenger_cost is None or baseline_cost is None or baseline_cost == 0:
        return False

    return challenger_cost <= baseline_cost * (1 - _COST_MARGIN + _EPSILON)


def _is_meaningfully_costlier(challenger_cost: float | None, baseline_cost: float | None) -> bool:
    if challenger_cost is None or baseline_cost is None:
        return False
    if baseline_cost == 0:
        return challenger_cost > 0

    return challenger_cost >= baseline_cost * (1 + _COST_MARGIN - _EPSILON)


def _is_meaningfully_faster(challenger_ms: float, baseline_ms: float) -> bool:
    if baseline_ms <= 0:
        return False

    return challenger_ms <= baseline_ms * (1 - _LATENCY_MARGIN + _EPSILON)
