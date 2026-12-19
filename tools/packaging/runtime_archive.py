from __future__ import annotations

import lzma
import os
import posixpath
import shutil
import tarfile
from dataclasses import dataclass
from typing import BinaryIO

from tools.packaging.macho import MACHO_MAGICS

MACHO_PREFIX_LENGTH = 4


@dataclass(frozen=True)
class RuntimeBinary:
    name: str
    path: str


def normalized_entry_name(member: tarfile.TarInfo) -> str | None:
    """The archive member's safe relative path, or None when it can escape the root."""
    name = member.name.rstrip("/") if member.isdir() else member.name
    if not name or name.startswith("/") or "\x00" in name or "\\" in name:
        return None
    parts = name.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    return name


def has_safe_link(name: str, target: str) -> bool:
    """Whether a symbolic link target stays inside the archive root."""
    if not target or target.startswith("/") or "\x00" in target or "\\" in target:
        return False
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), target))
    return resolved != ".." and not resolved.startswith("../") and not resolved.startswith("/")


def entry_problem(member: tarfile.TarInfo, name: str | None) -> str | None:
    """Why an archive member is unsafe, or None when it may be inspected."""
    if name is None:
        return f"unsafe entry name {member.name!r}"
    if member.isreg() or member.isdir():
        return None
    if member.issym():
        return None if has_safe_link(name, member.linkname) else f"unsafe symbolic link {name!r}"
    return f"unsupported entry type for {name!r}"


def copy_macho(stream: BinaryIO, name: str, destination: str) -> RuntimeBinary | None:
    """Copy one regular archive member into the private folder when it starts as Mach-O."""
    prefix = stream.read(MACHO_PREFIX_LENGTH)
    if prefix not in MACHO_MAGICS:
        return None
    path = os.path.join(destination, *name.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as output:
        output.write(prefix)
        shutil.copyfileobj(stream, output)
    return RuntimeBinary(name, path)


def extract_runtime_machos(archive: str, destination: str) -> tuple[list[RuntimeBinary], list[str]]:
    """Validate every runtime archive entry and copy its regular Mach-O files into `destination`."""
    binaries: list[RuntimeBinary] = []
    seen: set[str] = set()
    try:
        with tarfile.open(archive, "r:xz") as tar:
            for member in tar:
                name = normalized_entry_name(member)
                problem = entry_problem(member, name)
                if problem is not None:
                    return [], [f"the runtime archive {archive} has an {problem}"]
                if name in seen:
                    return [], [f"the runtime archive {archive} repeats entry {name!r}"]
                seen.add(name)
                if not member.isreg():
                    continue
                stream = tar.extractfile(member)
                if stream is None:
                    raise tarfile.ReadError(f"missing data for {name}")
                with stream:
                    binary = copy_macho(stream, name, destination)
                if binary is not None:
                    binaries.append(binary)
    except (tarfile.TarError, lzma.LZMAError, OSError, EOFError) as error:
        return [], [f"the runtime archive {archive} cannot be read: {error}"]

    if not binaries:
        return [], [f"the runtime archive {archive} holds no Mach-O binaries to verify"]

    return binaries, []
