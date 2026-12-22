from __future__ import annotations

import os
import re
from itertools import count

from ..recall.store import read_private, write_private
from .limits import MAX_FILE_BYTES

SUFFIX = ".bad"


def keep(target: str, content: bytes) -> None:
    """Keep a file that could not be read whole beside the new one, never in place of an earlier copy."""
    if any(_holds(copy, content) for copy in copies(target)):
        return

    names = (f"{target}{SUFFIX}" if number == 1 else f"{target}{SUFFIX}.{number}" for number in count(1))
    write_private(next(name for name in names if not os.path.lexists(name)), content)


def copies(target: str) -> list[str]:
    """The files kept aside for this one."""
    folder, name = os.path.split(os.path.abspath(target))
    kept = re.compile(re.escape(name + SUFFIX) + r"(\.\d+)?")

    return [os.path.join(folder, entry) for entry in sorted(os.listdir(folder)) if kept.fullmatch(entry)]


def _holds(copy: str, content: bytes) -> bool:
    try:
        return read_private(copy, MAX_FILE_BYTES) == content
    except OSError:                          # not a copy this can read, so not one it may count on
        return False
