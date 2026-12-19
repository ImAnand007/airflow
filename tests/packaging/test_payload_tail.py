import lzma
import tarfile
from pathlib import Path

import pytest

from tools.packaging.payload_entries import MAXIMUM_TRAILING_BYTES, validate_entries

ENTRY_NAME = "bin/python3"
BODY = b"python"
EXECUTABLE = 0o755
END_BLOCKS = 2


def _pad_block(body: bytes) -> bytes:
    return body + b"\0" * (-len(body) % tarfile.BLOCKSIZE)


def _compact_tar(end_blocks: int = END_BLOCKS) -> bytes:
    info = tarfile.TarInfo(ENTRY_NAME)
    info.mode = EXECUTABLE
    info.size = len(BODY)
    header = info.tobuf(format=tarfile.USTAR_FORMAT)
    return header + _pad_block(BODY) + b"\0" * (end_blocks * tarfile.BLOCKSIZE)


def _archive_with_trailing(tmp_path: Path, trailing: bytes) -> Path:
    path = tmp_path / "runtime.tar.xz"
    path.write_bytes(lzma.compress(_compact_tar() + trailing))
    return path


def test_a_compact_archive_without_trailing_data_passes(tmp_path: Path) -> None:
    path = _archive_with_trailing(tmp_path, b"")

    validate_entries(path, "runtime")


def test_a_nonzero_byte_after_the_end_marker_is_rejected(tmp_path: Path) -> None:
    path = _archive_with_trailing(tmp_path, b"x")

    with pytest.raises(ValueError, match="unexpected trailing data"):
        validate_entries(path, "runtime")


def test_a_nonzero_byte_after_zero_padding_is_rejected(tmp_path: Path) -> None:
    path = _archive_with_trailing(tmp_path, b"\0" * 100 + b"x")

    with pytest.raises(ValueError, match="unexpected trailing data"):
        validate_entries(path, "runtime")


def test_a_nonzero_byte_inside_the_second_end_marker_block_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "runtime.tar.xz"
    path.write_bytes(lzma.compress(_compact_tar(end_blocks=1) + b"x"))

    with pytest.raises(ValueError, match="unexpected trailing data"):
        validate_entries(path, "runtime")


def test_zero_trailing_bytes_at_the_limit_pass(tmp_path: Path) -> None:
    path = _archive_with_trailing(tmp_path, b"\0" * MAXIMUM_TRAILING_BYTES)

    validate_entries(path, "runtime")


def test_zero_trailing_bytes_above_the_limit_are_rejected(tmp_path: Path) -> None:
    path = _archive_with_trailing(tmp_path, b"\0" * (MAXIMUM_TRAILING_BYTES + 1))

    with pytest.raises(ValueError, match="unreasonable trailing data"):
        validate_entries(path, "runtime")


def test_trailing_bytes_after_a_large_member_are_rejected(tmp_path: Path) -> None:
    body = b"a" * (tarfile.BLOCKSIZE * 24)
    info = tarfile.TarInfo(ENTRY_NAME)
    info.mode = EXECUTABLE
    info.size = len(body)
    raw = info.tobuf(format=tarfile.USTAR_FORMAT) + _pad_block(body)
    raw += b"\0" * (END_BLOCKS * tarfile.BLOCKSIZE)
    path = tmp_path / "runtime.tar.xz"
    path.write_bytes(lzma.compress(raw + b"x"))

    with pytest.raises(ValueError, match="unexpected trailing data"):
        validate_entries(path, "runtime")
