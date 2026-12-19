from __future__ import annotations

import sqlite3
from pathlib import Path

from ..metrics import database
from .policy import MODELS, Policy

_MINIMUM_SAMPLES = 5
_HISTORY = 100
_QUERY = """
SELECT model, AVG(first_ms), AVG(cost_usd)
FROM (
    SELECT model, first_ms, cost_usd, outcome
    FROM events WHERE kind='model' AND provider=? AND images=0
    ORDER BY at DESC LIMIT ?
)
GROUP BY model HAVING COUNT(*)>=? AND COUNT(first_ms)=COUNT(*) AND COUNT(cost_usd)=COUNT(*)
    AND MIN(outcome='ok')=1
"""


def preferred(path: Path, account: str, policy: Policy) -> str | None:
    """In balanced mode, prefer a previously used faster option without higher observed cost."""
    selected = policy.selection(account)
    if selected or policy.primary != account or account not in MODELS or not path.exists():
        return selected

    provider = "openrouter" if account == "key" else account
    try:
        with database.connection(path) as connection:
            if not database.is_enabled_in(connection) or not database.has_table(connection, "events"):
                return None
            rows = connection.execute(_QUERY, (provider, _HISTORY, _MINIMUM_SAMPLES))
            history = {name: (latency, cost) for name, latency, cost in rows}
    except (OSError, sqlite3.Error):
        return None

    choices = MODELS[account]
    default = choices[0]
    if default not in history:
        return None

    # Selecting a different model vendor in a gateway requires an explicit choice.
    same_family = choices[:2] if account == "key" else choices
    candidates = [model for model in same_family if model in history and history[model][1] <= history[default][1]]
    fastest = min(candidates, key=lambda model: history[model])
    return fastest if fastest != default else None
