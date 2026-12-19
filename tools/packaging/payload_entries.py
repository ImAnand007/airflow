from __future__ import annotations

import lzma
import posixpath
import re
import stat
import tarfile
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

from tools.packaging.runtime_archive import entry_problem, normalized_entry_name

MAXIMUM_MEMBERS = 100_000
MAXIMUM_UNCOMPRESSED_BYTES = 4 * (1 << 30)
MAXIMUM_PATH_BYTES = 1024
MAXIMUM_COMPONENT_BYTES = 255
MAXIMUM_TRAILING_BYTES = 1 << 20
MAXIMUM_VERSION_BYTES = 1024
SETUID_SETGID = stat.S_ISUID | stat.S_ISGID
EXECUTABLE_BITS = 0o111
RUNTIME_DESTINATION = "runtime"
CORE_DESTINATION = "core"
MODELS_PREFIX = "models/"
MODEL_SLUG_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*")
RUNTIME_INTERPRETER = "bin/python3"
REQUIRED_CORE_FILES = ("runtime/server.py", "VERSION", "data/models.lock.json")
REQUIRED_MODEL_FILES = ("config.json", "model.safetensors")
REQUIRED_MODEL_FILES_BY_DESTINATION = {
    "models/selector": REQUIRED_MODEL_FILES,
    "models/prefilter": REQUIRED_MODEL_FILES,
    "models/stt": (*REQUIRED_MODEL_FILES, "packed.json"),
}
DIRECTORY_KIND = "directory"
FILE_KIND = "file"


@dataclass(frozen=True)
class RegularFile:
    size: int
    mode: int


@dataclass
class ArchiveScan:
    destination: str
    member_count: int = 0
    uncompressed_bytes: int = 0
    explicit_names: set[str] = field(default_factory=set)
    explicit_keys: set[str] = field(default_factory=set)
    kinds: dict[str, str] = field(default_factory=dict)
    directory_names: dict[str, str] = field(default_factory=dict)
    regular_files: dict[str, RegularFile] = field(default_factory=dict)
    symlinks: dict[str, str] = field(default_factory=dict)

    def add(self, member: tarfile.TarInfo) -> None:
        if self.member_count >= MAXIMUM_MEMBERS:
            raise ValueError("archive exceeds the 100000 member limit")
        self.member_count += 1
        name = _checked_entry_name(member)
        _check_permissions(member)
        self._record_layout(member, name)
        self._record_content(member, name)

    def _record_layout(self, member: tarfile.TarInfo, name: str) -> None:
        key = _canonical_key(name)
        if name in self.explicit_names:
            raise ValueError("archive repeats an entry")
        if key in self.explicit_keys:
            raise ValueError("archive has a casefold or normalization collision")
        for prefix in _parent_paths(name):
            self._record_directory(prefix)
        kind = DIRECTORY_KIND if member.isdir() else FILE_KIND
        self._record_kind(key, name, kind)
        self.explicit_names.add(name)
        self.explicit_keys.add(key)

    def _record_directory(self, path: str) -> None:
        key = _canonical_key(path)
        if self.kinds.get(key) == FILE_KIND:
            raise ValueError("archive entry has a non-directory parent")
        if key in self.directory_names and self.directory_names[key] != path:
            raise ValueError("archive has a casefold or normalization collision")
        self.kinds[key] = DIRECTORY_KIND
        self.directory_names[key] = path

    def _record_kind(self, key: str, name: str, kind: str) -> None:
        existing = self.kinds.get(key)
        if existing is not None and existing != kind:
            raise ValueError("archive entry is both a file and a directory")
        if kind == DIRECTORY_KIND and existing == DIRECTORY_KIND and self.directory_names.get(key) != name:
            raise ValueError("archive has a casefold or normalization collision")
        self.kinds[key] = kind
        if kind == DIRECTORY_KIND:
            self.directory_names[key] = name

    def _record_content(self, member: tarfile.TarInfo, name: str) -> None:
        if member.size < 0:
            raise ValueError("archive entry has an invalid size")
        if (member.isdir() or member.issym()) and member.size != 0:
            raise ValueError("archive entry has a nonzero declared size")
        self.uncompressed_bytes += member.size
        if self.uncompressed_bytes > MAXIMUM_UNCOMPRESSED_BYTES:
            raise ValueError("archive exceeds the 4 GiB uncompressed limit")
        if member.isdir():
            return
        if member.issym():
            self._record_symlink(member.linkname, name)
            return
        self.regular_files[name] = RegularFile(member.size, member.mode)

    def _record_symlink(self, target: str, name: str) -> None:
        if self.destination != RUNTIME_DESTINATION:
            raise ValueError("only the runtime archive may contain symbolic links")
        if not _is_sibling_basename(target):
            raise ValueError("runtime symbolic links must target a sibling basename")
        self.symlinks[name] = target

    def finish(self) -> None:
        if self.member_count == 0:
            raise ValueError("archive is empty")
        if not self.regular_files:
            raise ValueError("archive contains no files")
        self._check_symlinks()
        self._check_required()
        if self.uncompressed_bytes == 0:
            raise ValueError("archive has zero uncompressed bytes")

    def _check_symlinks(self) -> None:
        for name, target in self.symlinks.items():
            sibling = posixpath.join(posixpath.dirname(name), target)
            if sibling not in self.regular_files:
                raise ValueError("runtime symbolic link must target a regular sibling")

    def _check_required(self) -> None:
        if self.destination == RUNTIME_DESTINATION:
            self._check_runtime_interpreter()
        elif self.destination == CORE_DESTINATION:
            self._check_core_files()
        else:
            self._check_model_files()

    def _check_runtime_interpreter(self) -> None:
        if RUNTIME_INTERPRETER not in self.symlinks:
            self._require_executable_regular(RUNTIME_INTERPRETER, RUNTIME_INTERPRETER)
            return
        target = self.symlinks[RUNTIME_INTERPRETER]
        sibling = posixpath.join(posixpath.dirname(RUNTIME_INTERPRETER), target)
        self._require_executable_regular(sibling, f"bin/python3 link target {target}")

    def _require_executable_regular(self, path: str, label: str) -> None:
        file = self.regular_files.get(path)
        if file is None:
            raise ValueError(f"runtime archive is missing {label}")
        if file.size == 0:
            raise ValueError(f"runtime archive has an empty {label}")
        if (file.mode & EXECUTABLE_BITS) == 0:
            raise ValueError(f"runtime archive has a non-executable {label}")

    def _check_core_files(self) -> None:
        for required in REQUIRED_CORE_FILES:
            self._require_nonempty_regular(required, CORE_DESTINATION)

    def _check_model_files(self) -> None:
        for required in REQUIRED_MODEL_FILES_BY_DESTINATION.get(self.destination, ()):
            self._require_nonempty_regular(required, self.destination)

    def _require_nonempty_regular(self, required: str, archive_label: str) -> None:
        file = self.regular_files.get(required)
        if file is None:
            raise ValueError(f"{archive_label} archive is missing {required}")
        if file.size == 0:
            raise ValueError(f"{archive_label} archive has an empty {required}")


def validate_entries(path: Path, destination: str, release: str | None = None) -> int:
    """Validate a payload archive's entries without extracting them.

    Caps are 100000 members, 4 GiB uncompressed, 1024-byte paths, 255-byte components and 1 MiB trailing data.

    Args:
        path: Path of the .tar.xz archive to inspect.
        destination: Payload destination such as runtime, core or models/<slug>.
        release: Release string the core VERSION file must match, when given.

    Returns:
        Total uncompressed bytes of the archive entries.

    Raises:
        ValueError: If the archive is invalid, unsafe or incomplete.
    """
    _validate_destination(destination)
    scan = ArchiveScan(destination)
    try:
        with lzma.open(path, "rb") as stream:
            with tarfile.open(fileobj=stream, mode="r:") as archive:
                for member in archive:
                    is_version = (destination == CORE_DESTINATION and release is not None
                                  and normalized_entry_name(member) == "VERSION")
                    scan.add(member)
                    if is_version:
                        _check_version_member(archive, member, release)
            end_marker = stream.read(tarfile.BLOCKSIZE)
            if end_marker.strip(b"\0"):
                raise ValueError("archive has unexpected trailing data")
            _check_trailing_data(stream)
    except (tarfile.TarError, lzma.LZMAError, OSError, EOFError, UnicodeError) as error:
        raise ValueError("invalid or malformed .tar.xz archive") from error

    scan.finish()
    return scan.uncompressed_bytes


def _check_version_member(archive: tarfile.TarFile, member: tarfile.TarInfo, release: str) -> None:
    if not member.isreg():
        raise ValueError("core VERSION must be a regular file")
    if member.size > MAXIMUM_VERSION_BYTES:
        raise ValueError(f"core VERSION is larger than {MAXIMUM_VERSION_BYTES} bytes")

    stream = archive.extractfile(member)
    if stream is None:
        raise ValueError("core VERSION must be a regular file")

    with stream:
        content = stream.read(member.size)
    if len(content) != member.size:
        raise ValueError("invalid or malformed .tar.xz archive")
    if content.rstrip(b"\r\n") != release.encode("utf-8"):
        raise ValueError(f"core VERSION does not match release {release!r}")


def _validate_destination(destination: str) -> None:
    if destination in (RUNTIME_DESTINATION, CORE_DESTINATION):
        return
    if not destination.startswith(MODELS_PREFIX):
        raise ValueError("unsupported payload destination")
    slug = destination[len(MODELS_PREFIX):]
    if MODEL_SLUG_PATTERN.fullmatch(slug) is None:
        raise ValueError("unsupported payload destination")


def _check_trailing_data(stream: BinaryIO) -> None:
    trailing = stream.read(MAXIMUM_TRAILING_BYTES + 1)
    if len(trailing) > MAXIMUM_TRAILING_BYTES:
        raise ValueError("archive has unreasonable trailing data")
    if trailing.strip(b"\0"):
        raise ValueError("archive has unexpected trailing data")


def _checked_entry_name(member: tarfile.TarInfo) -> str:
    name = normalized_entry_name(member)
    problem = entry_problem(member, name)
    if name is None:
        raise ValueError("archive contains an unsafe entry name")
    if problem is not None:
        raise ValueError(_rejection_reason(member))
    _check_path_length(name)
    return name


def _rejection_reason(member: tarfile.TarInfo) -> str:
    if member.issym():
        return "archive contains an unsafe symbolic link"
    if member.islnk():
        return "archive contains a hard link"
    if member.isdev():
        return "archive contains a device or special entry"
    return "archive contains an unsupported entry type"


def _check_path_length(name: str) -> None:
    if len(name.encode("utf-8")) > MAXIMUM_PATH_BYTES:
        raise ValueError("archive entry path is too long")
    if any(len(part.encode("utf-8")) > MAXIMUM_COMPONENT_BYTES for part in name.split("/")):
        raise ValueError("archive entry path component is too long")


def _check_permissions(member: tarfile.TarInfo) -> None:
    if member.mode & SETUID_SETGID:
        raise ValueError("archive entry has setuid or setgid permissions")


def _is_sibling_basename(target: str) -> bool:
    if not target or target in (".", "..") or any(character in target for character in ("/", "\\", "\x00")):
        return False
    try:
        encoded = target.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return len(encoded) <= MAXIMUM_COMPONENT_BYTES


def _parent_paths(name: str) -> list[str]:
    parts = name.split("/")
    return ["/".join(parts[:index]) for index in range(1, len(parts))]


def _canonical_key(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()
