from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from . import database, queries
from .schema import Event


class Store:
    def __init__(self, path: Path, clock: Callable[[], float] = time.time) -> None:
        """Create a store for the SQLite database at path, timestamping with clock."""
        self.path = Path(path)
        self._clock = clock
        self._lock = threading.RLock()

    def enabled(self) -> bool:
        """Report whether the person records usage and the stored preferences keep it on."""
        from .. import preferences
        if not preferences.metrics():
            return False

        with self._lock:
            if not self.path.exists():
                return True

            try:
                with database.connection(self.path) as connection:
                    return database.is_enabled_in(connection)
            except (sqlite3.Error, OSError):
                return False

    def set_enabled(self, enabled: bool) -> bool:
        """Persist whether event collection is enabled."""
        if not isinstance(enabled, bool):
            raise ValueError("enabled must be a boolean")

        with self._lock:
            try:
                database.prepare_storage(self.path)
                with database.connection(self.path) as connection:
                    connection.execute(queries.BEGIN_IMMEDIATE)
                    database.ensure_schema(connection)
                    connection.execute(
                        queries.UPSERT_PREFERENCE, (queries.PREFERENCES_ROW_ID, int(enabled))
                    )
                    connection.commit()
            except (sqlite3.Error, OSError):
                return False

            return True

    def record(self, event: Event) -> bool:
        """Store an event unless collection is disabled or storage fails."""
        if not isinstance(event, Event):
            raise TypeError("event must be an Event")

        with self._lock:
            if not self.enabled():
                return False

            try:
                return self._insert(event)
            except (sqlite3.Error, OSError):
                return False

    def month_cost(self) -> float | None:
        """Sum known costs for the current local calendar month."""
        with self._lock:
            if not self.path.exists():
                return 0.0

            month_start, next_month_start = self._current_month_bounds()

            try:
                with database.connection(self.path) as connection:
                    if not database.has_table(connection, "events"):
                        return 0.0

                    row = connection.execute(
                        queries.MONTH_COST, (month_start, next_month_start)
                    ).fetchone()
            except (sqlite3.Error, OSError):
                return None

            if row is None or row[0] is None:
                return 0.0

            return float(row[0])

    def _insert(self, event: Event) -> bool:
        at = float(self._clock())
        database.prepare_storage(self.path)

        with database.connection(self.path) as connection:
            connection.execute(queries.BEGIN_IMMEDIATE)
            if not database.is_enabled_in(connection):
                connection.rollback()
                return False

            database.ensure_schema(connection)
            connection.execute(queries.INSERT_EVENT, _event_values(event, at))
            connection.commit()

        return True

    def _current_month_bounds(self) -> tuple[float, float]:
        local_now = datetime.fromtimestamp(self._clock())
        month_start = local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if month_start.month == 12:
            next_month_start = month_start.replace(year=month_start.year + 1, month=1)
        else:
            next_month_start = month_start.replace(month=month_start.month + 1)

        return month_start.timestamp(), next_month_start.timestamp()


def _event_values(event: Event, at: float) -> tuple[object, ...]:
    return (
        at,
        event.kind,
        event.provider,
        event.model,
        event.duration_ms,
        event.first_ms,
        event.input_tokens,
        event.output_tokens,
        event.cached_tokens,
        event.reasoning_tokens,
        event.cost_usd,
        event.images,
        event.actions,
        event.audio_seconds,
        event.outcome,
        event.first_line_ms,
    )
