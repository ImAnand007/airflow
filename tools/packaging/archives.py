from __future__ import annotations

import hashlib
import lzma
import os
import tarfile

FIXED_MTIME = 0
PRODUCTION_PRESET = 6
LEGACY_EXTREME_PRESET = 9 | lzma.PRESET_EXTREME


def archive_entries(root: str) -> list[tuple[str, str]]:
    """Every entry to pack, as (absolute path, name inside the archive), sorted by name."""
    entries: list[tuple[str, str]] = []
    for base, directories, files in os.walk(root):
        directories.sort()
        for name in sorted(directories) + sorted(files):
            full = os.path.join(base, name)
            arcname = os.path.relpath(full, root).replace(os.sep, "/")
            entries.append((full, arcname))
    return sorted(entries, key=lambda entry: entry[1])


def build_archive(root: str, archive: str, preset: int = PRODUCTION_PRESET) -> None:
    """Write `archive` from the contents of `root` (they extract into a folder named by the caller).

    Args:
        root: Folder whose entries are packed.
        archive: Path of the tar.xz file to write.
        preset: LZMA compression preset; `LEGACY_EXTREME_PRESET` opts into the old maximum.
    """
    with tarfile.open(archive, "w:xz", preset=preset, format=tarfile.PAX_FORMAT) as tar:
        for full, arcname in archive_entries(root):
            info = tar.gettarinfo(full, arcname=arcname)
            info.mtime = FIXED_MTIME
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            if info.isreg():
                with open(full, "rb") as file:
                    tar.addfile(info, file)
            else:
                tar.addfile(info)


def digest_and_size(path: str) -> tuple[str, int]:
    """The SHA-256 and the size in bytes of a file."""
    hasher = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            hasher.update(block)
    return hasher.hexdigest(), os.path.getsize(path)
