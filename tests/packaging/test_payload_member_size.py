import io
import lzma
import tarfile
from pathlib import Path

import pytest

from tools.packaging.payload_entries import MAXIMUM_UNCOMPRESSED_BYTES, validate_entries


def _file(name: str, content: bytes, mode: int = 0o644) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.mode = mode
    info.size = len(content)
    return info


def _directory(name: str, size: int = 0) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.mode = 0o755
    info.type = tarfile.DIRTYPE
    info.size = size
    return info


def _symlink(name: str, target: str, size: int = 0) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.mode = 0o777
    info.type = tarfile.SYMTYPE
    info.linkname = target
    info.size = size
    return info


def _archive(path: Path, members: list[tuple[tarfile.TarInfo, bytes]]) -> Path:
    with tarfile.open(path, "w:xz", format=tarfile.PAX_FORMAT) as tar:
        for info, content in members:
            if info.isreg():
                tar.addfile(info, io.BytesIO(content))
                continue
            tar.addfile(info)
    return path


def _header_archive(path: Path, header: tarfile.TarInfo) -> Path:
    path.write_bytes(lzma.compress(header.tobuf(format=tarfile.USTAR_FORMAT) + b"\0" * 1024))
    return path


def _runtime_members() -> list[tuple[tarfile.TarInfo, bytes]]:
    return [(_file("bin/python3.12", b"python", mode=0o755), b"python")]


def test_a_directory_with_a_nonzero_declared_size_is_refused(tmp_path: Path) -> None:
    path = _archive(tmp_path / "core.tar.xz", [
        (_file("VERSION", b"0.1.0\n"), b"0.1.0\n"),
        (_directory("extra", size=1), b""),
    ])

    with pytest.raises(ValueError, match="nonzero declared size"):
        validate_entries(path, "core")


def test_a_symlink_with_a_nonzero_declared_size_is_refused(tmp_path: Path) -> None:
    path = _archive(tmp_path / "runtime.tar.xz", [
        *_runtime_members(),
        (_symlink("bin/python3", "python3.12", size=1), b""),
    ])

    with pytest.raises(ValueError, match="nonzero declared size"):
        validate_entries(path, "runtime")


@pytest.mark.parametrize(("header", "destination"), [
    (_directory("extra", size=MAXIMUM_UNCOMPRESSED_BYTES + 1), "core"),
    (_symlink("bin/python3", "python3.12", size=MAXIMUM_UNCOMPRESSED_BYTES + 1), "runtime"),
])
def test_a_large_declared_size_is_refused_before_the_byte_limit(
        tmp_path: Path, header: tarfile.TarInfo, destination: str) -> None:
    path = _header_archive(tmp_path / "payload.tar.xz", header)

    with pytest.raises(ValueError, match="nonzero declared size"):
        validate_entries(path, destination)


def test_zero_size_directories_and_symlinks_are_accepted(tmp_path: Path) -> None:
    path = _archive(tmp_path / "runtime.tar.xz", [
        *_runtime_members(),
        (_directory("extra"), b""),
        (_symlink("bin/python3", "python3.12"), b""),
    ])

    assert validate_entries(path, "runtime") == len(b"python")
