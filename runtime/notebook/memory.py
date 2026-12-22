import hashlib
from dataclasses import dataclass, replace

from ..axtree import untrusted_text
from ..pagenote import MAX_SOURCE_CHARS, page_note
from . import limits
from .schema import PageRead, from_contract


@dataclass(frozen=True)
class _Kept:
    read: PageRead
    identity: bytes
    is_clipped: bool = False
    place: str = ""          # the part of an app a text was kept for without being asked; empty for a read of the planner


def _identity(read: PageRead) -> bytes:
    source = read.source.encode("utf-8", "surrogatepass")
    body = (read.text or read.note).encode("utf-8", "surrogatepass")
    return hashlib.sha256(len(source).to_bytes(8, "big") + source + body).digest()


def _fit_escaped(text: str, char_limit: int) -> str:
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if len(untrusted_text(text[:middle])) <= char_limit:
            low = middle
        else:
            high = middle - 1

    return text[:low]


def _retain(read: PageRead) -> PageRead:
    source = read.source[:MAX_SOURCE_CHARS]
    text = read.text[:limits.LATEST_READ_CHARS]
    if len(untrusted_text(text)) > limits.LATEST_ESCAPED_CHARS:
        text = _fit_escaped(text, limits.LATEST_ESCAPED_CHARS)

    return PageRead(source=source, text=text, note="")


def _clip_older(text: str) -> str:
    if len(text) <= limits.OLDER_READ_CHARS:
        return text

    length = len(text)
    tail_chars = min(limits.OLDER_READ_TAIL_CHARS, length - limits.OLDER_READ_CHARS - 1)
    head = text[:limits.OLDER_READ_CHARS]
    tail = text[length - tail_chars:]
    omitted = length - len(head) - len(tail)
    marker = limits.OMISSION_MARKER.format(omitted=omitted)

    return head + marker + tail


def _render(read: PageRead) -> str:
    return page_note(read.source, read.text)


class Notebook:
    def __init__(self) -> None:
        self._kept: list[_Kept] = []

    @property
    def reads(self) -> tuple[PageRead, ...]:
        """The successful reads kept for the task, oldest first."""
        return tuple(entry.read for entry in self._kept)

    def __bool__(self) -> bool:
        """Whether the notebook holds any successful read."""
        return bool(self._kept)

    def remember(self, note: str, rows: list[str], place: str = "") -> bool:
        """Keep a successful read; a failed read returns False and stores nothing.

        Args:
            note: The note of the read.
            rows: The title and the text it read, none when it failed.
            place: What brought the task back to it, for one the planner did not ask for: it takes the place of what the
                same part of the app said before.
        """
        read = from_contract(note, rows)
        if read is None:
            return False

        identity = _identity(read)
        self._kept = [entry for entry in self._kept if entry.identity != identity and not (place and entry.place == place)]
        self._kept.append(_Kept(_retain(read), identity, place=place))
        self._bound_places()
        self._trim_older()
        self._bound()

        return True

    def notes(self) -> list[str]:
        """The kept reads in reading order, the latest full and the older bounded."""
        return [_render(entry.read) for entry in self._kept]

    def clear(self) -> None:
        """Forget every read of the task."""
        self._kept.clear()

    def _trim_older(self) -> None:
        for index, entry in enumerate(self._kept[:-1]):
            if entry.is_clipped or len(entry.read.text) <= limits.OLDER_READ_CHARS:
                continue

            read = entry.read
            clipped = PageRead(read.source, _clip_older(read.text), read.note)
            self._kept[index] = replace(entry, read=clipped, is_clipped=True)

    def _bound(self) -> None:
        while len(self._kept) > limits.MAX_READS:
            self._drop_one()

        while len(self._kept) > 1 and self._over_budget():
            self._drop_one()

    def _bound_places(self) -> None:
        kept_for_a_place = [entry for entry in self._kept if entry.place]
        if len(kept_for_a_place) > limits.MOST_PLACES:
            self._kept.remove(kept_for_a_place[0])

    def _drop_one(self) -> None:
        """Forget the oldest text that nobody asked for, or else the oldest one."""
        self._kept.remove(next((entry for entry in self._kept if entry.place), self._kept[0]))

    def _over_budget(self) -> bool:
        return self._total_chars() > limits.MAX_TOTAL_CHARS or self._retained_chars() > limits.MAX_TOTAL_CHARS

    def _total_chars(self) -> int:
        return sum(len(_render(entry.read)) for entry in self._kept)

    def _retained_chars(self) -> int:
        return sum(len(entry.read.source) + len(entry.read.text) + len(entry.read.note) for entry in self._kept)
