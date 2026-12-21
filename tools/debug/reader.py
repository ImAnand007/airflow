from __future__ import annotations

import heapq
import json
import math
import os
import stat
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

SOURCE_NAMES = ("session", "decisions", "usage", "debug")
LOG_SUFFIX = ".jsonl"
READ_CHUNK_BYTES = 64 * 1024
MAXIMUM_RECORD_BYTES = 256 * 1024
MAXIMUM_LAST_ROWS = 10_000
FINGERPRINT_BYTES = 64
_OPEN_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
_OPEN_FLAGS |= getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_BINARY", 0)

type RawRow = dict[str, object]
type RowProjector = Callable[[str, RawRow], RawRow | None]


def _is_current_user(entry: os.stat_result) -> bool:
    getuid = getattr(os, "getuid", None)
    return getuid is None or entry.st_uid == getuid()
def is_owned_regular(entry: os.stat_result) -> bool:
    """Whether the entry is a single-link regular file owned by the current user."""
    return stat.S_ISREG(entry.st_mode) and entry.st_nlink == 1 and _is_current_user(entry)
def is_safe_directory(path: Path) -> bool:
    """Whether the path is a real directory owned by the current user."""
    try:
        entry = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(entry.st_mode) and _is_current_user(entry)
def open_owned_regular(path: Path) -> tuple[int, os.stat_result] | None:
    """Open a safe regular file without following links, returning its descriptor and stat."""
    try:
        before = os.lstat(path)
        if not is_owned_regular(before):
            return None
        descriptor = os.open(path, _OPEN_FLAGS)
    except OSError:
        return None
    try:
        after = os.fstat(descriptor)
    except OSError:
        os.close(descriptor)
        return None
    if not is_owned_regular(after) or (after.st_dev, after.st_ino) != (before.st_dev, before.st_ino):
        os.close(descriptor)
        return None
    return descriptor, after
class RecordBuffer:
    """Collect newline-ended records with bounded memory and oversized-record skipping."""
    def __init__(self, maximum_bytes: int = MAXIMUM_RECORD_BYTES) -> None:
        self._maximum_bytes = maximum_bytes
        self._partial = bytearray()
        self._is_discarding = False
    def feed(self, chunk: bytes) -> list[bytes]:
        """Consume bytes and return the completed records within the size limit."""
        records: list[bytes] = []
        start = 0
        while start < len(chunk):
            newline = chunk.find(b"\n", start)
            if newline == -1:
                self._append(chunk[start:])
                break
            completed = self._append(chunk[start:newline])
            if completed and not self._is_discarding:
                records.append(bytes(self._partial))
            self._partial.clear()
            self._is_discarding = False
            start = newline + 1
        return records
    def discard_until_newline(self) -> None:
        """Ignore the current unfinished record until its terminating newline."""
        self._partial.clear()
        self._is_discarding = True
    def reset(self) -> None:
        """Forget any unfinished record."""
        self._partial.clear()
        self._is_discarding = False
    def _append(self, fragment: bytes) -> bool:
        if self._is_discarding:
            return False
        if len(self._partial) + len(fragment) > self._maximum_bytes:
            self._partial.clear()
            self._is_discarding = True
            return False
        self._partial.extend(fragment)
        return True
@dataclass
class _FileState:
    source: str
    path: Path
    descriptor: int | None = None
    identity: tuple[int, int] | None = None
    offset: int = 0
    fingerprint: bytes = b""
    buffer: RecordBuffer = field(default_factory=RecordBuffer)
    def close(self) -> None:
        if self.descriptor is not None:
            try:
                os.close(self.descriptor)
            except OSError:
                pass
        self.descriptor = None
        self.identity = None
        self.offset = 0
        self.fingerprint = b""
        self.buffer.reset()
    def adopt(self, descriptor: int, identity: tuple[int, int], offset: int = 0) -> None:
        self.close()
        self.descriptor = descriptor
        self.identity = identity
        self.offset = offset
def parse_record(line: bytes) -> RawRow | None:
    """Decode one JSON object line, rejecting invalid UTF-8, non-finite numbers and other shapes."""
    try:
        parsed = json.loads(line.decode("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(parsed, dict) or not all(isinstance(key, str) for key in parsed):
        return None
    return parsed
def _reject_constant(value: str) -> object:
    raise ValueError(value)
def project_row(projector: RowProjector, source: str, raw: RawRow) -> tuple[float, RawRow] | None:
    """Project an untrusted row and retain it only when it has a finite numeric time."""
    try:
        payload = projector(source, raw)
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    value = payload.get("time")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        time_value = float(value)
    except OverflowError:
        return None
    return (time_value, payload) if math.isfinite(time_value) else None
def _read_records(descriptor: int) -> Iterator[bytes]:
    buffer = RecordBuffer()
    while True:
        try:
            chunk = os.read(descriptor, READ_CHUNK_BYTES)
        except OSError:
            return
        if not chunk:
            return
        yield from buffer.feed(chunk)
def _iterate_file(path: Path, source: str, projector: RowProjector) -> Iterator[tuple[float, RawRow]]:
    opened = open_owned_regular(path)
    if opened is None:
        return
    descriptor, _ = opened
    try:
        for line in _read_records(descriptor):
            raw = parse_record(line)
            if raw is None:
                continue
            projected = project_row(projector, source, raw)
            if projected is not None:
                yield projected
    finally:
        try:
            os.close(descriptor)
        except OSError:
            pass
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
def _read_at(descriptor: int, offset: int, length: int) -> bytes:
    if length <= 0:
        return b""
    try:
        os.lseek(descriptor, offset, os.SEEK_SET)
        return os.read(descriptor, length)
    except OSError:
        return b""
class LogFollower:
    """Poll the four log files incrementally from their current end."""
    def __init__(self, logs_directory: Path, projector: RowProjector) -> None:
        self._logs_directory = logs_directory
        self._projector = projector
        self._states = {source: _FileState(source, logs_directory / f"{source}{LOG_SUFFIX}") for source in SOURCE_NAMES}
        self._establish_baseline()
    def poll(self) -> Iterator[RawRow]:
        """Yield projected rows appended since the previous poll."""
        if not is_safe_directory(self._logs_directory):
            return
        for source in SOURCE_NAMES:
            yield from self._poll_source(self._states[source])
    def close(self) -> None:
        """Close every tracked log file."""
        for state in self._states.values():
            state.close()
    def _establish_baseline(self) -> None:
        if not is_safe_directory(self._logs_directory):
            return
        for state in self._states.values():
            opened = open_owned_regular(state.path)
            if opened is None:
                continue
            descriptor, entry = opened
            state.adopt(descriptor, (entry.st_dev, entry.st_ino), entry.st_size)
            state.fingerprint = _read_at(descriptor, 0, min(FINGERPRINT_BYTES, entry.st_size))
            if entry.st_size > 0 and _read_at(descriptor, entry.st_size - 1, 1) != b"\n":
                state.buffer.discard_until_newline()
    def _sync(self, state: _FileState) -> int | None:
        try:
            entry = os.lstat(state.path)
        except OSError:
            state.close()
            return None
        if not is_owned_regular(entry):
            state.close()
            return None
        identity = (entry.st_dev, entry.st_ino)
        if state.descriptor is None or state.identity != identity:
            opened = open_owned_regular(state.path)
            if opened is None:
                state.close()
                return None
            descriptor, opened_entry = opened
            state.adopt(descriptor, (opened_entry.st_dev, opened_entry.st_ino))
        return state.descriptor
    def _poll_source(self, state: _FileState) -> Iterator[RawRow]:
        descriptor = self._sync(state)
        if descriptor is None:
            return
        try:
            size = os.fstat(descriptor).st_size
        except OSError:
            state.close()
            return
        fingerprint = _read_at(descriptor, 0, len(state.fingerprint)) if state.fingerprint else b""
        if size < state.offset or fingerprint != state.fingerprint:
            state.offset = 0
            state.buffer.reset()
            state.fingerprint = _read_at(descriptor, 0, min(FINGERPRINT_BYTES, size))
        try:
            os.lseek(descriptor, state.offset, os.SEEK_SET)
        except OSError:
            return
        while True:
            try:
                chunk = os.read(descriptor, READ_CHUNK_BYTES)
            except OSError:
                return
            if not chunk:
                break
            state.offset += len(chunk)
            for line in state.buffer.feed(chunk):
                raw = parse_record(line)
                if raw is None:
                    continue
                projected = project_row(self._projector, state.source, raw)
                if projected is not None:
                    yield projected[1]
        if len(state.fingerprint) < FINGERPRINT_BYTES:
            try:
                size = os.fstat(descriptor).st_size
            except OSError:
                return
            state.fingerprint = _read_at(descriptor, 0, min(FINGERPRINT_BYTES, size))
