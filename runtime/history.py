from __future__ import annotations

import os

from .session import LOG


def decisions_path(folder: str | None = None) -> str:
    """Where the decision log sits: beside the session log, or in the folder a test gives."""
    return os.path.join(folder if folder is not None else os.path.dirname(LOG), "decisions.jsonl")


def clear_decisions(folder: str | None = None) -> int:
    """Remove the decision log and its rotations, and say how many lines went."""
    path = decisions_path(folder)
    location, base = os.path.dirname(path) or ".", os.path.basename(path)
    entries = 0
    for name in _files(location, base):
        file_path = os.path.join(location, name)
        count = _count(file_path)
        try:
            os.remove(file_path)
        except OSError:
            continue
        entries += count
    return entries


def _files(folder: str, base: str) -> list[str]:
    try:
        names = os.listdir(folder)
    except OSError:
        return []

    return sorted(name for name in names if name == base or _is_rotation(name, base))


def _is_rotation(name: str, base: str) -> bool:
    prefix = base + "."
    if not name.startswith(prefix):
        return False

    suffix = name[len(prefix):]
    return bool(suffix) and suffix.isascii() and suffix.isdigit()


def _count(path: str) -> int:
    try:
        with open(path, encoding="utf-8") as file:
            return sum(1 for line in file if line.strip())
    except OSError:
        return 0
