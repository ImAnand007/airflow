from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from threading import Lock

from ..errors import OverBudget
from ..metrics import database
from ..planner import BrainError
from .policy import Policy

_CREATE = """CREATE TABLE IF NOT EXISTS allowance (
    month TEXT PRIMARY KEY, usd REAL NOT NULL DEFAULT 0, pending INTEGER NOT NULL DEFAULT 0,
    incomplete INTEGER NOT NULL DEFAULT 0)"""


class Allowance:
    def __init__(self, path: Path, now: Callable[[], datetime] = datetime.now):
        self.path = path
        self.now = now
        self._lock = Lock()

    def reserve(self, policy: Policy) -> str | None:
        """Gate new API calls when limited, including concurrent speculative calls."""
        if not policy.limit_cents:
            return None

        month = self.now().strftime("%Y-%m")
        try:
            with self._lock:
                self._reserve(month, policy.limit_cents)
        except (OSError, sqlite3.Error) as error:
            raise BrainError("Cannot check the monthly API limit") from error
        return month

    def _reserve(self, month: str, cents: int) -> None:
        database.prepare_storage(self.path)
        with database.connection(self.path) as connection, connection:
            connection.execute(_CREATE)
            connection.execute("DELETE FROM allowance WHERE month < ?", (month,))
            connection.execute("INSERT OR IGNORE INTO allowance(month) VALUES (?)", (month,))
            changes = connection.execute(
                "UPDATE allowance SET pending=1 WHERE month=? AND pending=0 AND incomplete=0 AND usd*100 < ?",
                (month, cents),
            )
            if not changes.rowcount:
                raise OverBudget("Monthly API budget reached, pending or incomplete")

    def settle(self, month: str | None, cost: float | None) -> None:
        """Only the current month's aggregate is retained, independently of usage history."""
        if month is None:
            return

        try:
            with self._lock, database.connection(self.path) as connection, connection:
                connection.execute(
                    "UPDATE allowance SET pending=0, usd=usd+?, incomplete=max(incomplete,?) WHERE month=?",
                    (cost or 0.0, int(cost is None), month),
                )
        except (OSError, sqlite3.Error) as error:
            raise BrainError("Cannot update the monthly API limit") from error
