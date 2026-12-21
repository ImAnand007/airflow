from __future__ import annotations

import os
import shutil
import stat


def is_link_or_reparse_point(path: str) -> bool:
    """Whether `path` is a symbolic link or a Windows reparse point."""
    info = os.lstat(path)
    if stat.S_ISLNK(info.st_mode):
        return True

    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(getattr(info, "st_file_attributes", 0) & reparse_flag)


def copy_tree_without_links(source: str, destination: str) -> None:
    """Copy a tree, refusing any symbolic link or reparse point.

    Args:
        source: Folder or file to copy.
        destination: Path to write, its parents created as needed.

    Raises:
        ValueError: A link, reparse point or unsupported entry is found.
    """
    if is_link_or_reparse_point(source):
        raise ValueError(f"a symbolic link or reparse point is not allowed: {source}")

    if os.path.isdir(source):
        os.makedirs(destination, exist_ok=True)
        for name in sorted(os.listdir(source)):
            copy_tree_without_links(os.path.join(source, name), os.path.join(destination, name))
        return

    if not os.path.isfile(source):
        raise ValueError(f"an unsupported entry is not allowed: {source}")

    shutil.copy2(source, destination)
