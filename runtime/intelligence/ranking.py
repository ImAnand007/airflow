from __future__ import annotations

import sqlite3
from pathlib import Path

from ..metrics import database
from .policy import API_ACCOUNTS, MODELS, Policy

_MINIMUM_SAMPLES = 5
_HISTORY = 100
_FIRST_LINE_QUERY = """
SELECT model, AVG(first_line_ms), AVG(cost_usd)
FROM (
    SELECT model, first_line_ms, cost_usd, outcome
    FROM events WHERE kind='model' AND provider=? AND images=0
    ORDER BY at DESC LIMIT ?
)
GROUP BY model HAVING COUNT(*)>=? AND COUNT(first_line_ms)=COUNT(*) AND COUNT(cost_usd)=COUNT(*)
    AND MIN(outcome='ok')=1
"""
_FIRST_TOKEN_QUERY = """
SELECT model, AVG(first_ms), AVG(cost_usd)
FROM (
    SELECT model, first_ms, cost_usd, outcome
    FROM events WHERE kind='model' AND provider=? AND images=0
    ORDER BY at DESC LIMIT ?
)
GROUP BY model HAVING COUNT(*)>=? AND COUNT(first_ms)=COUNT(*) AND COUNT(cost_usd)=COUNT(*)
    AND MIN(outcome='ok')=1
"""
_FIRST_LINE_MODELS = """
SELECT DISTINCT model FROM (
    SELECT model, first_line_ms
    FROM events WHERE kind='model' AND provider=? AND images=0
    ORDER BY at DESC LIMIT ?
) WHERE first_line_ms IS NOT NULL
"""


def preferred(path: Path, account: str, policy: Policy) -> str | None:
    """Prefer a previously used faster same-family option without higher observed cost."""
    selected = policy.selection(account)
    if selected or policy.primary != account or account not in API_ACCOUNTS or not path.exists():
        return selected

    provider = "openrouter" if account == "key" else account
    choices = MODELS[account]
    family = _automatic_family(account, choices)
    try:
        with database.connection(path) as connection:
            if not database.is_enabled_in(connection) or not database.has_table(connection, "events"):
                return None
            use_first_line = _has_first_line_column(connection) and _has_first_line_data(
                connection, provider, family
            )
            history = _load_history(connection, provider, use_first_line)
    except (OSError, sqlite3.Error):
        return None

    default = choices[0]
    if default not in history:
        return None

    candidates = [model for model in family if model in history and history[model][1] <= history[default][1]]
    fastest = min(candidates, key=lambda model: history[model])
    if fastest == default or history[fastest][0] >= history[default][0]:
        return None

    return fastest


def _automatic_family(account: str, choices: tuple[str, ...]) -> tuple[str, ...]:
    if account == "key":
        return choices[:2]

    if account == "vercel":
        return tuple(model for model in choices if model.startswith("google/gemini-"))

    return choices


def _has_first_line_column(connection: sqlite3.Connection) -> bool:
    columns = connection.execute("PRAGMA table_info(events)").fetchall()
    return any(column[1] == "first_line_ms" for column in columns)


def _has_first_line_data(connection: sqlite3.Connection, provider: str,
                         family: tuple[str, ...]) -> bool:
    rows = connection.execute(_FIRST_LINE_MODELS, (provider, _HISTORY))
    return any(model in family for (model,) in rows)


def _load_history(connection: sqlite3.Connection, provider: str,
                  use_first_line: bool) -> dict[str, tuple[float, float]]:
    query = _FIRST_LINE_QUERY if use_first_line else _FIRST_TOKEN_QUERY
    rows = connection.execute(query, (provider, _HISTORY, _MINIMUM_SAMPLES))
    return {model: (latency, cost) for model, latency, cost in rows}
