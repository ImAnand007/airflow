from __future__ import annotations

import os
import sqlite3
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from . import queries


def prepare_storage(path: Path) -> None:
    """Create the database directory and owner-only empty file when missing."""
    directory = path.parent
    directory.mkdir(parents=True, exist_ok=True, mode=queries.DIRECTORY_MODE)
    if directory.is_symlink() or path.is_symlink():
        raise OSError("Unsafe usage database path")
    restrict_permissions(directory, queries.DIRECTORY_MODE)

    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, queries.FILE_MODE)
    except FileExistsError:
        if path.is_file():
            restrict_permissions(path, queries.FILE_MODE)
        return

    try:
        os.fchmod(descriptor, queries.FILE_MODE)
    finally:
        os.close(descriptor)


def restrict_permissions(path: Path, allowed_mode: int) -> None:
    """Remove permission bits outside allowed_mode without adding any."""
    current_mode = stat.S_IMODE(path.stat().st_mode)
    restricted_mode = current_mode & allowed_mode
    if restricted_mode != current_mode:
        os.chmod(path, restricted_mode)


@contextmanager
def connection(path: Path) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection that always closes on exit."""
    if path.is_symlink() or path.parent.is_symlink():
        raise OSError("Unsafe usage database path")
    database = sqlite3.connect(path, timeout=queries.CONNECTION_TIMEOUT_IN_SECONDS)
    database.execute("PRAGMA trusted_schema = OFF")
    try:
        yield database
    finally:
        database.close()


def ensure_schema(connection: sqlite3.Connection) -> None:
    """Create the events and preferences tables and time index when missing."""
    connection.execute(queries.CREATE_EVENTS_TABLE)
    connection.execute(queries.CREATE_EVENTS_TIME_INDEX)
    connection.execute(queries.CREATE_PREFERENCES_TABLE)
    connection.commit()


def has_table(connection: sqlite3.Connection, name: str) -> bool:
    """Report whether the database contains the named table."""
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def is_enabled_in(connection: sqlite3.Connection) -> bool:
    """Read the stored preference, defaulting to enabled when absent."""
    if not has_table(connection, "preferences"):
        return True

    row = connection.execute(
        "SELECT enabled FROM preferences WHERE id = ?", (queries.PREFERENCES_ROW_ID,)
    ).fetchone()
    return row is None or row[0] == 1
