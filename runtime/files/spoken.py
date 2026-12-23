from __future__ import annotations

import os
from functools import lru_cache

from ..lang import all_packs, fold

HOME = "~"
FOLDERS = "folders"


def with_real_folder(asked: str) -> str:
    """A path from the person's folder with its first folder by the name it has on the disk.

    The window that shows it writes that name in the person's language ("Documentos" for "Documents"), and so may the
    planner. A folder that really has the name that was written is left as it is.
    """
    parts = asked.split(os.sep)
    if len(parts) < 2 or parts[0] != HOME or os.path.lexists(os.path.expanduser(os.path.join(HOME, parts[1]))):
        return asked

    return os.sep.join((_real_folders().get(fold(parts[1]), os.path.join(HOME, parts[1])), *parts[2:]))


@lru_cache(maxsize=1)
def _real_folders() -> dict[str, str]:
    """The folders that every person has, by each name that a language gives them."""
    named = [pair for pack in all_packs() for pair in (pack.fast.get(FOLDERS) or {}).items()]

    return {fold(str(name)): path for name, path in named if str(path).startswith(HOME + os.sep)}
