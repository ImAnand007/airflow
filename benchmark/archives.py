from __future__ import annotations

import os
from collections.abc import Mapping, Sequence


def snapshot(folder: str) -> dict[str, int]:
    """The modification time in nanoseconds of every file directly in `folder`, keyed by name."""
    if not os.path.isdir(folder):
        return {}

    return {name: os.stat(os.path.join(folder, name)).st_mtime_ns
            for name in os.listdir(folder) if os.path.isfile(os.path.join(folder, name))}


def is_fresh(path: str, before: Mapping[str, int]) -> bool:
    """Whether `path` was written since `before` was taken, so it is not a result left from earlier."""
    try:
        modified = os.stat(path).st_mtime_ns
    except FileNotFoundError:
        return False

    return before.get(os.path.basename(path)) != modified


def require_fresh_named(folder: str, before: Mapping[str, int], names: Sequence[str]) -> list[str]:
    """The output files a command just wrote under fixed names, refusing a missing or stale one.

    Raises:
        ValueError: If one of the named files is missing or was not rewritten.
    """
    found = []
    for name in names:
        path = os.path.join(folder, name)
        if not is_fresh(path, before):
            raise ValueError(f"the command did not write a fresh {name}")
        found.append(path)

    return found


def require_fresh_timestamped(folder: str, before: Mapping[str, int], prefix: str) -> list[str]:
    """The one output file a command just wrote under a timestamp, refusing none or several.

    Raises:
        ValueError: If the folder does not hold exactly one fresh `prefix*.json` file.
    """
    candidates = [name for name in os.listdir(folder) if name.startswith(prefix) and name.endswith(".json")]
    fresh = sorted(name for name in candidates if is_fresh(os.path.join(folder, name), before))
    if len(fresh) != 1:
        raise ValueError(f"the command wrote {len(fresh)} fresh {prefix}*.json files, expected one")

    return [os.path.join(folder, fresh[0])]


def archive(paths: Sequence[str], names: Sequence[str], folder: str) -> list[str]:
    """Move each output into `folder` under its archive name, refusing to overwrite one there."""
    os.makedirs(folder, exist_ok=True)

    archived = []
    for path, name in zip(paths, names, strict=True):
        target = os.path.join(folder, name)
        if os.path.exists(target):
            raise FileExistsError(f"{target} already exists")
        os.replace(path, target)
        archived.append(target)

    return archived
