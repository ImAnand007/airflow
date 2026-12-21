from __future__ import annotations

import heapq
import os
from collections.abc import Generator, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from .files import close_descriptor, is_owned_regular, is_safe_directory, open_owned_regular
from .records import MAXIMUM_RECORD_BYTES, RawRow, RecordDecoder, RowProjector

SOURCE_NAMES = ("session", "decisions", "usage", "debug")
LOG_SUFFIX = ".jsonl"
READ_CHUNK_BYTES = 64 * 1024
MAXIMUM_LAST_ROWS = 10_000
FINGERPRINT_BYTES = 64
POLL_BUDGET_BYTES = 2 * MAXIMUM_RECORD_BYTES


@dataclass
class _FileCursor:
    descriptor: int
    identity: tuple[int, int]
    decoder: RecordDecoder
    offset: int = 0
    fingerprint: bytes = b""


@dataclass
class _FileState:
    source: str
    path: Path
    cursor: _FileCursor | None = None
    retired: list[_FileCursor] = field(default_factory=list)


@dataclass
class _ReadBudget:
    remaining: int

    def is_spent(self) -> bool:
        """Whether the budget has no bytes left."""
        return self.remaining <= 0

    def spend(self, count: int) -> None:
        """Record bytes read against the budget."""
        self.remaining -= count


def _read_at(descriptor: int, offset: int, length: int) -> bytes:
    if length <= 0:
        return b""
    try:
        os.lseek(descriptor, offset, os.SEEK_SET)
        return os.read(descriptor, length)
    except OSError:
        return b""


def _fingerprint_before(descriptor: int, offset: int) -> bytes:
    length = min(FINGERPRINT_BYTES, offset)
    if length <= 0:
        return b""
    return _read_at(descriptor, offset - length, length)


def _fingerprint_matches(cursor: _FileCursor) -> bool:
    expected = cursor.fingerprint
    if len(expected) != min(FINGERPRINT_BYTES, cursor.offset):
        return False
    if not expected:
        return True
    current = _read_at(cursor.descriptor, cursor.offset - len(expected), len(expected))
    return current == expected


def _reset_cursor(cursor: _FileCursor) -> None:
    cursor.offset = 0
    cursor.fingerprint = b""
    cursor.decoder.reset()


def _update_fingerprint(cursor: _FileCursor, chunk: bytes) -> None:
    if len(chunk) >= FINGERPRINT_BYTES:
        cursor.fingerprint = chunk[-FINGERPRINT_BYTES:]
        return
    cursor.fingerprint = (cursor.fingerprint + chunk)[-FINGERPRINT_BYTES:]


def _prepare_cursor(cursor: _FileCursor) -> bool:
    try:
        size = os.fstat(cursor.descriptor).st_size
    except OSError:
        return False
    if size < cursor.offset or not _fingerprint_matches(cursor):
        _reset_cursor(cursor)
    return True


def _read_cursor(cursor: _FileCursor, budget: _ReadBudget) -> Generator[tuple[float, RawRow], None, bool]:
    if not _prepare_cursor(cursor):
        return True
    try:
        os.lseek(cursor.descriptor, cursor.offset, os.SEEK_SET)
    except OSError:
        return True
    while not budget.is_spent():
        length = min(READ_CHUNK_BYTES, budget.remaining)
        try:
            chunk = os.read(cursor.descriptor, length)
        except OSError:
            return True
        if not chunk:
            return True
        budget.spend(len(chunk))
        cursor.offset += len(chunk)
        _update_fingerprint(cursor, chunk)
        yield from cursor.decoder.feed(chunk)
    return False


def _read_records(descriptor: int, source: str, projector: RowProjector) -> Iterator[tuple[float, RawRow]]:
    decoder = RecordDecoder(source, projector)
    while True:
        try:
            chunk = os.read(descriptor, READ_CHUNK_BYTES)
        except OSError:
            return
        if not chunk:
            return
        yield from decoder.feed(chunk)


def _iterate_file(path: Path, source: str, projector: RowProjector) -> Iterator[tuple[float, RawRow]]:
    opened = open_owned_regular(path)
    if opened is None:
        return
    descriptor, _ = opened
    try:
        yield from _read_records(descriptor, source, projector)
    finally:
        close_descriptor(descriptor)


def read_recent(logs_directory: Path, projector: RowProjector, limit: int) -> list[RawRow]:
    """Read the most recent distinct rows chronologically across the four log files."""
    if limit <= 0 or not is_safe_directory(logs_directory):
        return []
    retained: list[tuple[float, int, int, RawRow]] = []
    sequence = 0
    for source_rank, source in enumerate(SOURCE_NAMES):
        path = logs_directory / f"{source}{LOG_SUFFIX}"
        for projected in _iterate_file(path, source, projector):
            entry = (projected[0], source_rank, sequence, projected[1])
            sequence += 1
            if len(retained) < limit:
                heapq.heappush(retained, entry)
            elif entry > retained[0]:
                heapq.heapreplace(retained, entry)
    return [entry[3] for entry in sorted(retained, key=lambda entry: entry[:3])]


class LogFollower:
    def __init__(self, logs_directory: Path, projector: RowProjector) -> None:
        self._logs_directory = logs_directory
        self._projector = projector
        self._states = {
            source: _FileState(source, logs_directory / f"{source}{LOG_SUFFIX}")
            for source in SOURCE_NAMES
        }
        self._establish_baseline()

    def poll(self, maximum_bytes: int = POLL_BUDGET_BYTES) -> Iterator[RawRow]:
        """Yield projected rows appended since the previous poll."""
        if not is_safe_directory(self._logs_directory):
            return
        for source in SOURCE_NAMES:
            state = self._states[source]
            budget = _ReadBudget(max(0, maximum_bytes))
            for projected in self._poll_source(state, budget):
                yield projected[1]

    def close(self) -> None:
        """Close every tracked log file."""
        for state in self._states.values():
            self._close_cursor(state.cursor)
            state.cursor = None
            for cursor in state.retired:
                self._close_cursor(cursor)
            state.retired.clear()

    def _close_cursor(self, cursor: _FileCursor | None) -> None:
        if cursor is None:
            return
        close_descriptor(cursor.descriptor)

    def _new_cursor(self, source: str, descriptor: int, identity: tuple[int, int], offset: int = 0) -> _FileCursor:
        decoder = RecordDecoder(source, self._projector)
        cursor = _FileCursor(descriptor, identity, decoder, offset)
        cursor.fingerprint = _fingerprint_before(descriptor, offset)
        return cursor

    def _establish_baseline(self) -> None:
        if not is_safe_directory(self._logs_directory):
            return
        for state in self._states.values():
            opened = open_owned_regular(state.path)
            if opened is None:
                continue
            descriptor, entry = opened
            identity = (entry.st_dev, entry.st_ino)
            cursor = self._new_cursor(state.source, descriptor, identity, entry.st_size)
            if entry.st_size > 0 and _read_at(descriptor, entry.st_size - 1, 1) != b"\n":
                cursor.decoder.discard_until_newline()
            state.cursor = cursor

    def _retire_current(self, state: _FileState) -> None:
        if state.cursor is None:
            return
        state.retired.append(state.cursor)
        state.cursor = None

    def _sync_cursor(self, state: _FileState) -> _FileCursor | None:
        try:
            entry = os.lstat(state.path)
        except OSError:
            self._retire_current(state)
            return None
        if not is_owned_regular(entry):
            self._retire_current(state)
            return None
        identity = (entry.st_dev, entry.st_ino)
        if state.cursor is not None and state.cursor.identity == identity:
            return state.cursor
        self._retire_current(state)
        opened = open_owned_regular(state.path)
        if opened is None:
            return None
        descriptor, opened_entry = opened
        new_identity = (opened_entry.st_dev, opened_entry.st_ino)
        state.cursor = self._new_cursor(state.source, descriptor, new_identity)
        return state.cursor

    def _drain_retired(self, state: _FileState, budget: _ReadBudget) -> Iterator[tuple[float, RawRow]]:
        while state.retired and not budget.is_spent():
            cursor = state.retired[0]
            reached_end = yield from _read_cursor(cursor, budget)
            if not reached_end:
                return
            state.retired.pop(0)
            self._close_cursor(cursor)

    def _poll_source(self, state: _FileState, budget: _ReadBudget) -> Iterator[tuple[float, RawRow]]:
        self._sync_cursor(state)
        yield from self._drain_retired(state, budget)
        if state.retired or state.cursor is None:
            return
        yield from _read_cursor(state.cursor, budget)
