from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from ..actiontext import quoted_line
from ..host.files import Entry, Files, Kind
from . import words
from .places import PathRefused, folder_at, shown
from .work import WorkRefused

MOST_ENTRIES = 200
TITLE = "the folder {path}: {number} files and folders, the last changed first"
CUT = " ({most} of them here)"
EMPTY = "(nothing in it)"
FOLDER = "folder"
UNITS = ("bytes", "KB", "MB", "GB", "TB")
STEP = 1000


def listing(files: Files, asked: str) -> tuple[str, str]:
    """What a folder is called and what is in it, for a note.

    Raises:
        WorkRefused: It is not one of the person's folders, or it cannot be read.
    """
    try:
        path = folder_at(asked)
        kind = files.kind_of(path)
        if kind is not Kind.FOLDER:
            raise WorkRefused((words.NO_FOLDER if kind is None else words.NOT_A_FOLDER).format(path=shown(path)))

        entries = files.entries(path)
    except PathRefused as refused:
        raise WorkRefused(str(refused)) from refused
    except PermissionError as refused:
        raise WorkRefused(words.NOT_ALLOWED) from refused
    except OSError as refused:
        raise WorkRefused(words.FAILED.format(why=refused.strerror or refused)) from refused

    return _title(path, len(entries)), _rows(entries)


def _title(path: str, number: int) -> str:
    title = TITLE.format(path=shown(path), number=number)

    return title + CUT.format(most=MOST_ENTRIES) if number > MOST_ENTRIES else title


def _rows(entries: Sequence[Entry]) -> str:
    newest = sorted(entries, key=lambda entry: (-entry.changed_at, entry.name))[:MOST_ENTRIES]

    return "\n".join(map(_row, newest)) or EMPTY


def _row(entry: Entry) -> str:
    """One name between quotes, as a line has to have it, with what tells it from the others."""
    name = quoted_line("", (entry.name,)).strip()
    size = FOLDER if entry.kind is Kind.FOLDER else _size(entry.size_in_bytes)

    return f"{name}  {size}  {datetime.fromtimestamp(entry.changed_at):%Y-%m-%d %H:%M}"


def _size(size_in_bytes: int) -> str:
    size, unit = float(size_in_bytes), 0
    while size >= STEP and unit < len(UNITS) - 1:
        size, unit = size / STEP, unit + 1

    return f"{size:.0f} {UNITS[unit]}" if unit == 0 else f"{size:.1f} {UNITS[unit]}"
