import io
import tarfile
from pathlib import Path

import pytest

from tools.packaging import runtime_archive

MACHO = b"\xcf\xfa\xed\xfe" + b"payload"


def _add_file(tar: tarfile.TarFile, name: str, content: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(content)
    tar.addfile(info, io.BytesIO(content))


def _add_special(tar: tarfile.TarFile, name: str, kind: bytes, target: str = "") -> None:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.linkname = target
    tar.addfile(info)


def _archive(path: Path, entries: list[tuple[str, str, bytes | str]]) -> Path:
    with tarfile.open(path, "w:xz") as tar:
        for name, kind, value in entries:
            if kind == "file":
                _add_file(tar, name, value)
            elif kind == "dir":
                info = tarfile.TarInfo(name)
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
            elif kind == "symlink":
                _add_special(tar, name, tarfile.SYMTYPE, str(value))
            elif kind == "hardlink":
                _add_special(tar, name, tarfile.LNKTYPE, str(value))

    return path


def test_extracting_a_runtime_archive_returns_only_its_macho_files(tmp_path: Path) -> None:
    archive = _archive(tmp_path / "runtime.tar.xz", [
        ("bin/", "dir", ""),
        ("bin/python3.12", "file", MACHO),
        ("bin/python3", "symlink", "python3.12"),
        ("lib/libpython.dylib", "file", MACHO + b"lib"),
        ("notes.txt", "file", b"notes"),
    ])
    folder = tmp_path / "out"

    binaries, problems = runtime_archive.extract_runtime_machos(str(archive), str(folder))

    assert problems == []
    assert {binary.name for binary in binaries} == {"bin/python3.12", "lib/libpython.dylib"}
    assert all(Path(binary.path).read_bytes().startswith(MACHO[:4]) for binary in binaries)
    assert not (folder / "notes.txt").exists()
    assert not (folder / "bin" / "python3").exists()


@pytest.mark.parametrize("name", ["../escape", "/escape", "bin/../../escape", "bin//python", "./escape",
                                  "bin\\escape"])
def test_an_unsafe_runtime_archive_entry_name_is_refused(tmp_path: Path, name: str) -> None:
    archive = _archive(tmp_path / "runtime.tar.xz", [(name, "file", MACHO)])
    folder = tmp_path / "out"

    binaries, problems = runtime_archive.extract_runtime_machos(str(archive), str(folder))

    assert binaries == []
    assert any("runtime archive" in problem and "unsafe" in problem for problem in problems)
    assert not (tmp_path / "escape").exists()


def test_an_escaping_symbolic_link_in_the_runtime_archive_is_refused(tmp_path: Path) -> None:
    archive = _archive(tmp_path / "runtime.tar.xz", [
        ("bin/python3.12", "file", MACHO),
        ("bin/python3", "symlink", "../../escape"),
    ])
    folder = tmp_path / "out"

    binaries, problems = runtime_archive.extract_runtime_machos(str(archive), str(folder))

    assert binaries == []
    assert any("unsafe symbolic link" in problem for problem in problems)
    assert not (tmp_path / "escape").exists()


def test_a_hard_link_in_the_runtime_archive_is_refused(tmp_path: Path) -> None:
    archive = _archive(tmp_path / "runtime.tar.xz", [
        ("bin/python3.12", "file", MACHO),
        ("bin/python3", "hardlink", "bin/python3.12"),
    ])

    binaries, problems = runtime_archive.extract_runtime_machos(str(archive), str(tmp_path / "out"))

    assert binaries == []
    assert any("unsupported entry type" in problem for problem in problems)


def test_duplicate_runtime_archive_entries_are_refused(tmp_path: Path) -> None:
    archive = _archive(tmp_path / "runtime.tar.xz", [
        ("bin/python3.12", "file", MACHO),
        ("bin/python3.12", "file", MACHO),
    ])

    binaries, problems = runtime_archive.extract_runtime_machos(str(archive), str(tmp_path / "out"))

    assert binaries == []
    assert any("repeats entry" in problem for problem in problems)


def test_a_runtime_archive_without_macho_files_is_refused(tmp_path: Path) -> None:
    archive = _archive(tmp_path / "runtime.tar.xz", [("notes.txt", "file", b"notes")])

    binaries, problems = runtime_archive.extract_runtime_machos(str(archive), str(tmp_path / "out"))

    assert binaries == []
    assert any("no Mach-O" in problem for problem in problems)


def test_a_runtime_archive_that_is_not_an_xz_tar_is_refused(tmp_path: Path) -> None:
    archive = tmp_path / "runtime.tar.xz"
    archive.write_bytes(b"runtime")

    binaries, problems = runtime_archive.extract_runtime_machos(str(archive), str(tmp_path / "out"))

    assert binaries == []
    assert any("cannot be read" in problem for problem in problems)
