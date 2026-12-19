import io
import lzma
import stat
import tarfile
from pathlib import Path

import pytest

from tools.packaging.payload_entries import (
    MAXIMUM_COMPONENT_BYTES,
    MAXIMUM_MEMBERS,
    MAXIMUM_PATH_BYTES,
    MAXIMUM_UNCOMPRESSED_BYTES,
    validate_entries,
)

SPECIAL_TYPES = {
    "symlink": tarfile.SYMTYPE,
    "hardlink": tarfile.LNKTYPE,
    "char": tarfile.CHRTYPE,
    "block": tarfile.BLKTYPE,
    "fifo": tarfile.FIFOTYPE,
}
RUNTIME_ENTRIES = [
    ("bin/python3.12", "executable", b"python"),
    ("bin/python3", "symlink", "python3.12"),
]
CORE_ENTRIES = [
    ("runtime/server.py", "file", b"server"),
    ("VERSION", "file", b"0.1.0\n"),
    ("data/models.lock.json", "file", b"{}"),
]
MODEL_ENTRIES = [
    ("config.json", "file", b"{}"),
    ("model.safetensors", "file", b"weights"),
]


def _member(name: str, kind: str, mode: int | None) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.mode = mode if mode is not None else (0o755 if kind in ("dir", "executable") else 0o644)
    if kind in ("file", "executable"):
        return info
    if kind == "dir":
        info.type = tarfile.DIRTYPE
        return info
    info.type = SPECIAL_TYPES[kind]
    return info


def _write_member(tar: tarfile.TarFile, info: tarfile.TarInfo, value: bytes | str) -> None:
    if info.isreg():
        content = value if isinstance(value, bytes) else value.encode("utf-8")
        info.size = len(content)
        tar.addfile(info, io.BytesIO(content))
        return
    if info.issym() or info.islnk():
        info.linkname = str(value)
    tar.addfile(info)


def _archive(path: Path, entries: list[tuple[str, str, bytes | str]], mode: int | None = None) -> Path:
    with tarfile.open(path, "w:xz", format=tarfile.PAX_FORMAT) as tar:
        for name, kind, value in entries:
            _write_member(tar, _member(name, kind, mode), value)
    return path


def _header_archive(path: Path, name: str, size: int) -> Path:
    header = tarfile.TarInfo(name)
    header.size = size
    path.write_bytes(lzma.compress(header.tobuf(format=tarfile.USTAR_FORMAT) + b"\0" * 1024))
    return path


def _member_limit_archive(path: Path, count: int) -> Path:
    with lzma.open(path, "wb", preset=0) as stream:
        for index in range(count):
            stream.write(tarfile.TarInfo(f"f{index}").tobuf(format=tarfile.USTAR_FORMAT))
        stream.write(b"\0" * 1024)
    return path


@pytest.mark.parametrize(
    ("destination", "entries"),
    [
        ("runtime", RUNTIME_ENTRIES),
        ("core", CORE_ENTRIES),
        ("models/selector", MODEL_ENTRIES),
    ],
)
def test_valid_payload_archives_pass(tmp_path: Path, destination: str,
                                     entries: list[tuple[str, str, bytes | str]]) -> None:
    path = _archive(tmp_path / "payload.tar.xz", entries)

    validate_entries(path, destination)


def test_a_regular_bin_python3_is_a_valid_runtime_interpreter(tmp_path: Path) -> None:
    path = _archive(tmp_path / "runtime.tar.xz", [("bin/python3", "executable", b"python")])

    validate_entries(path, "runtime")


def test_a_non_xz_archive_is_invalid(tmp_path: Path) -> None:
    path = tmp_path / "runtime.tar.xz"
    path.write_bytes(b"runtime")

    with pytest.raises(ValueError, match="invalid"):
        validate_entries(path, "runtime")


def test_a_truncated_archive_is_malformed(tmp_path: Path) -> None:
    path = _archive(tmp_path / "runtime.tar.xz", RUNTIME_ENTRIES)
    data = path.read_bytes()
    path.write_bytes(data[:-8])

    with pytest.raises(ValueError, match="malformed"):
        validate_entries(path, "runtime")


def test_an_empty_archive_is_refused(tmp_path: Path) -> None:
    path = _archive(tmp_path / "runtime.tar.xz", [])

    with pytest.raises(ValueError, match="empty"):
        validate_entries(path, "runtime")


def test_a_repeated_entry_is_refused(tmp_path: Path) -> None:
    path = _archive(tmp_path / "core.tar.xz", [*CORE_ENTRIES, ("VERSION", "file", b"again")])

    with pytest.raises(ValueError, match="repeats"):
        validate_entries(path, "core")


def test_a_casefold_collision_is_refused(tmp_path: Path) -> None:
    path = _archive(tmp_path / "core.tar.xz", [
        *CORE_ENTRIES,
        ("notes.txt", "file", b"one"),
        ("NOTES.TXT", "file", b"two"),
    ])

    with pytest.raises(ValueError, match="collision"):
        validate_entries(path, "core")


def test_a_unicode_normalization_collision_is_refused(tmp_path: Path) -> None:
    path = _archive(tmp_path / "core.tar.xz", [
        *CORE_ENTRIES,
        ("caf\u00e9.txt", "file", b"one"),
        ("cafe\u0301.txt", "file", b"two"),
    ])

    with pytest.raises(ValueError, match="collision"):
        validate_entries(path, "core")


def test_a_file_cannot_conflict_with_an_implied_directory(tmp_path: Path) -> None:
    path = _archive(tmp_path / "core.tar.xz", [*CORE_ENTRIES, ("data", "file", b"data")])

    with pytest.raises(ValueError, match="directory"):
        validate_entries(path, "core")


def test_a_parent_file_before_its_child_is_refused(tmp_path: Path) -> None:
    path = _archive(tmp_path / "core.tar.xz", [("data", "file", b"data"), *CORE_ENTRIES])

    with pytest.raises(ValueError, match="non-directory parent"):
        validate_entries(path, "core")


def test_runtime_links_cannot_escape_the_archive(tmp_path: Path) -> None:
    path = _archive(tmp_path / "runtime.tar.xz", [
        ("bin/python3.12", "file", b"python"),
        ("bin/python3", "symlink", "../../escape"),
    ])

    with pytest.raises(ValueError, match="unsafe symbolic link"):
        validate_entries(path, "runtime")


def test_runtime_links_must_target_a_sibling_basename(tmp_path: Path) -> None:
    path = _archive(tmp_path / "runtime.tar.xz", [
        ("bin/python3.12", "file", b"python"),
        ("bin/python3", "symlink", "../bin/python3.12"),
    ])

    with pytest.raises(ValueError, match="sibling basename"):
        validate_entries(path, "runtime")


@pytest.mark.parametrize("entries", [
    [("bin/helper", "file", b"x"), ("bin/python3", "symlink", "python3.12")],
    [("bin/helper", "file", b"x"), ("bin/target", "dir", b""), ("bin/python3", "symlink", "target")],
    [("bin/helper", "file", b"x"), ("bin/python3.12", "file", b"python"),
     ("bin/chain", "symlink", "python3.12"), ("bin/python3", "symlink", "chain")],
])
def test_runtime_links_must_target_a_regular_sibling(tmp_path: Path,
                                                      entries: list[tuple[str, str, bytes | str]]) -> None:
    path = _archive(tmp_path / "runtime.tar.xz", entries)

    with pytest.raises(ValueError, match="regular sibling"):
        validate_entries(path, "runtime")


@pytest.mark.parametrize(("destination", "entries"), [
    ("core", [*CORE_ENTRIES, ("link", "symlink", "VERSION")]),
    ("models/selector", [*MODEL_ENTRIES, ("link", "symlink", "weights.bin")]),
])
def test_only_runtime_archives_may_contain_symbolic_links(
        tmp_path: Path, destination: str, entries: list[tuple[str, str, bytes | str]]) -> None:
    path = _archive(tmp_path / "payload.tar.xz", entries)

    with pytest.raises(ValueError, match="only the runtime"):
        validate_entries(path, destination)


def test_a_hard_link_is_refused(tmp_path: Path) -> None:
    path = _archive(tmp_path / "core.tar.xz", [*CORE_ENTRIES, ("copy", "hardlink", "VERSION")])

    with pytest.raises(ValueError, match="hard link"):
        validate_entries(path, "core")


@pytest.mark.parametrize("kind", ["char", "block", "fifo"])
def test_devices_and_special_entries_are_refused(tmp_path: Path, kind: str) -> None:
    path = _archive(tmp_path / "core.tar.xz", [*CORE_ENTRIES, ("special", kind, "")])

    with pytest.raises(ValueError, match="device"):
        validate_entries(path, "core")


@pytest.mark.parametrize("mode", [stat.S_ISUID | 0o755, stat.S_ISGID | 0o755])
def test_setuid_or_setgid_permissions_are_refused(tmp_path: Path, mode: int) -> None:
    path = _archive(tmp_path / "core.tar.xz", CORE_ENTRIES, mode=mode)

    with pytest.raises(ValueError, match="setuid or setgid"):
        validate_entries(path, "core")


def test_runtime_without_bin_python3_is_refused(tmp_path: Path) -> None:
    path = _archive(tmp_path / "runtime.tar.xz", [("bin/python3.12", "file", b"python")])

    with pytest.raises(ValueError, match="bin/python3"):
        validate_entries(path, "runtime")


@pytest.mark.parametrize("missing", [name for name, _, _ in CORE_ENTRIES])
def test_core_archive_missing_a_required_file_is_refused(tmp_path: Path, missing: str) -> None:
    entries = [entry for entry in CORE_ENTRIES if entry[0] != missing]
    path = _archive(tmp_path / "core.tar.xz", entries)

    with pytest.raises(ValueError) as error:
        validate_entries(path, "core")

    assert missing in str(error.value)


def test_an_entry_larger_than_four_gibibytes_is_refused(tmp_path: Path) -> None:
    path = _header_archive(tmp_path / "core.tar.xz", "runtime/server.py", MAXIMUM_UNCOMPRESSED_BYTES + 1)

    with pytest.raises(ValueError, match="4 GiB"):
        validate_entries(path, "core")


@pytest.mark.parametrize("name", [
    "a" * (MAXIMUM_COMPONENT_BYTES + 1),
    "/".join(["b" * MAXIMUM_COMPONENT_BYTES] * 5),
])
def test_unreasonable_path_lengths_are_refused(tmp_path: Path, name: str) -> None:
    assert len(name.encode("utf-8")) > MAXIMUM_PATH_BYTES or len(name) > MAXIMUM_COMPONENT_BYTES
    path = _archive(tmp_path / "core.tar.xz", [*CORE_ENTRIES, (name, "file", b"")])

    with pytest.raises(ValueError, match="too long"):
        validate_entries(path, "core")


def test_more_than_one_hundred_thousand_entries_are_refused(tmp_path: Path) -> None:
    path = _member_limit_archive(tmp_path / "models.tar.xz", MAXIMUM_MEMBERS + 1)

    with pytest.raises(ValueError, match="100000 member limit"):
        validate_entries(path, "models/selector")


def test_an_unsupported_destination_is_refused(tmp_path: Path) -> None:
    path = _archive(tmp_path / "payload.tar.xz", MODEL_ENTRIES)

    with pytest.raises(ValueError, match="unsupported payload destination"):
        validate_entries(path, "downloads")
