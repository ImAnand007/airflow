from __future__ import annotations

import os

from .session import LOG


def decisions_path(folder: str | None = None) -> str:
    """Where the decision log sits: beside the session log, or in the folder a test gives."""
    return os.path.join(folder if folder is not None else os.path.dirname(LOG), "decisions.jsonl")


def clear_decisions(folder: str | None = None) -> int:
    """Remove the decision log and its rotations, and say how many lines went."""
    path = decisions_path(folder)
    location, base = os.path.dirname(path), os.path.basename(path)
    entries = 0
    for name in _files(location, base):
        entries += _count(os.path.join(location, name))
        try:
            os.remove(os.path.join(location, name))
        except OSError:
            continue
    return entries


def _files(folder: str, base: str) -> list[str]:
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    return sorted(name for name in names if name == base or _is_rotation(name, base))


def _is_rotation(name: str, base: str) -> bool:
    return name.startswith(base + ".") and name[len(base) + 1:].isdigit()


def _count(path: str) -> int:
    try:
        with open(path, encoding="utf-8") as file:
            return sum(1 for line in file if line.strip())
    except OSError:
        return 0
