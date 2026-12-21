from ..pagenote import MAX_SOURCE_CHARS, page_note
from . import limits
from .schema import PageRead, from_contract


def _retain(read: PageRead) -> PageRead:
    source = read.source[:MAX_SOURCE_CHARS]
    text = read.text[:limits.LATEST_READ_CHARS]
    note = "" if text else read.note[:limits.OLDER_READ_CHARS]

    return PageRead(source=source, text=text, note=note)


def _identity(read: PageRead) -> tuple[str, str]:
    return read.source, read.text or read.note


def _render(read: PageRead, is_latest: bool) -> str:
    limit = limits.LATEST_READ_CHARS if is_latest else limits.OLDER_READ_CHARS
    body = read.text or read.note

    return page_note(read.source, body, limit)


class Notebook:
    def __init__(self) -> None:
        self._reads: list[PageRead] = []

    @property
    def reads(self) -> tuple[PageRead, ...]:
        """The successful reads kept for the task, oldest first."""
        return tuple(self._reads)

    def __bool__(self) -> bool:
        """Whether the notebook holds any successful read."""
        return bool(self._reads)

    def remember(self, note: str, rows: list[str]) -> bool:
        """Keep a successful read; a failed read returns False and stores nothing."""
        read = from_contract(note, rows)
        if read is None:
            return False

        retained = _retain(read)
        identity = _identity(retained)
        self._reads = [existing for existing in self._reads if _identity(existing) != identity]
        self._reads.append(retained)
        self._trim_older()
        self._bound()

        return True

    def notes(self) -> list[str]:
        """The kept reads in reading order, the latest full and the older bounded."""
        last = len(self._reads) - 1

        return [_render(read, index == last) for index, read in enumerate(self._reads)]

    def clear(self) -> None:
        """Forget every read of the task."""
        self._reads.clear()

    def _trim_older(self) -> None:
        for index, read in enumerate(self._reads[:-1]):
            if len(read.text) > limits.OLDER_READ_CHARS:
                kept = read.text[:limits.OLDER_READ_CHARS]
                self._reads[index] = PageRead(read.source, kept, read.note)

    def _bound(self) -> None:
        while len(self._reads) > limits.MAX_READS:
            self._reads.pop(0)

        while len(self._reads) > 1 and self._over_budget():
            self._reads.pop(0)

    def _over_budget(self) -> bool:
        return self._total_chars() > limits.MAX_TOTAL_CHARS or self._retained_chars() > limits.MAX_TOTAL_CHARS

    def _total_chars(self) -> int:
        last = len(self._reads) - 1

        return sum(len(_render(read, index == last)) for index, read in enumerate(self._reads))

    def _retained_chars(self) -> int:
        return sum(len(read.source) + len(read.text) + len(read.note) for read in self._reads)
