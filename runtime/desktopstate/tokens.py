from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .schema import DesktopRevisions, StructuralRevision, WindowKey
from .windows import Process


class RevisionReader(Protocol):
    def revisions(self, pid: int, window: object = None,
                  window_id: object | None = None) -> DesktopRevisions: ...


@dataclass(frozen=True)
class CaptureRequest:
    title: str | None
    window: object
    window_id: object | None
    exact: WindowKey | None


def capture_token(reader: RevisionReader, process: Process,
                  request: CaptureRequest) -> StructuralRevision:
    """Return the structural token for a request against one tracked process."""
    book = process.windows
    if request.exact is not None:
        key = request.exact if request.exact in book.items else book.exact_match(request.exact)
        if key is None:
            return _token(reader, process, request.title, request.exact, 0, request.exact)
        return _token(reader, process, key.title or request.title, key, book.items[key].epoch, key)
    keys = book.matching_keys(request.window, None)
    if len(keys) == 1:
        key = keys[0]
        return _token(reader, process, key.title or request.title, key, book.items[key].epoch, key)
    if keys:
        epoch = max(book.items[key].epoch for key in keys)
        return _token(reader, process, request.title, request.window, epoch)
    return _token(reader, process, request.title, None, 0)


def _token(reader: RevisionReader, process: Process, title: str | None, window: object,
           target_epoch: int, key: WindowKey | None = None) -> StructuralRevision:
    revisions = reader.revisions(process.pid, window)
    return StructuralRevision(
        process.pid, title if key is None else key.title or title,
        revisions, process.epoch, target_epoch, key,
    )
