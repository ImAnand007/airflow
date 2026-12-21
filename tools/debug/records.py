from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterator

MAXIMUM_RECORD_BYTES = 256 * 1024

type RawRow = dict[str, object]
type RowProjector = Callable[[str, RawRow], RawRow | None]


class RecordBuffer:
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


class RecordDecoder:
    def __init__(self, source: str, projector: RowProjector) -> None:
        self._source = source
        self._projector = projector
        self._buffer = RecordBuffer()

    def feed(self, chunk: bytes) -> Iterator[tuple[float, RawRow]]:
        """Decode a chunk into projected rows with a finite numeric time."""
        for line in self._buffer.feed(chunk):
            raw = parse_record(line)
            if raw is None:
                continue
            projected = project_row(self._projector, self._source, raw)
            if projected is not None:
                yield projected

    def discard_until_newline(self) -> None:
        """Ignore the current unfinished record until its terminating newline."""
        self._buffer.discard_until_newline()

    def reset(self) -> None:
        """Forget any unfinished record."""
        self._buffer.reset()
