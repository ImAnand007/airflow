from __future__ import annotations

import fnmatch
import os
from collections.abc import Iterator, Sequence

NEUTRAL_PREFIX = "/install"
BUILD_RECORD = "_sysconfigdata*.py"
SHOWN_FILES = 10


def erase(runtime: str, places: Sequence[str]) -> None:
    """Take the folders of the build machine out of the interpreter's own record of how it was built.

    Args:
        runtime: The pruned runtime folder.
        places: Absolute folders the runtime was made from or in.

    Raises:
        RuntimeError: When another file still names one of them.
    """
    marks = [os.path.abspath(place).encode("utf-8") for place in places]
    left = []
    for path in _files(runtime):
        with open(path, "rb") as file:
            contents = file.read()

        if not any(mark in contents for mark in marks):
            continue
        if not fnmatch.fnmatch(os.path.basename(path), BUILD_RECORD):
            left.append(os.path.relpath(path, runtime))
            continue

        for mark in marks:
            contents = contents.replace(mark, NEUTRAL_PREFIX.encode("utf-8"))
        with open(path, "wb") as file:
            file.write(contents)

    if left:
        shown = ", ".join(sorted(left)[:SHOWN_FILES])
        raise RuntimeError(f"{len(left)} files name a folder of this computer: {shown}")


def _files(root: str) -> Iterator[str]:
    for base, _directories, names in os.walk(root):
        for name in names:
            path = os.path.join(base, name)
            if os.path.isfile(path) and not os.path.islink(path):
                yield path
