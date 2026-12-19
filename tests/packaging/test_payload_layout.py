import io
import tarfile
from pathlib import Path

import pytest

from tools.packaging.payload_entries import validate_entries

CORE_ENTRIES = [
    ("runtime/server.py", "file", b"server"),
    ("VERSION", "file", b"0.1.0\n"),
    ("data/models.lock.json", "file", b"{}"),
]
MODEL_ENTRIES = [
    ("config.json", "file", b"{}"),
    ("model.safetensors", "file", b"weights"),
]
STT_ENTRIES = [
    *MODEL_ENTRIES,
    ("packed.json", "file", b"{}"),
]


def _archive(path: Path, entries: list[tuple[str, str, bytes | str]]) -> Path:
    with tarfile.open(path, "w:xz", format=tarfile.PAX_FORMAT) as archive:
        for name, kind, body in entries:
            info = tarfile.TarInfo(name)
            info.mode = 0o755 if kind in ("dir", "executable") else 0o644
            if kind == "dir":
                info.type = tarfile.DIRTYPE
                archive.addfile(info)
            elif kind == "symlink":
                info.type = tarfile.SYMTYPE
                info.linkname = str(body)
                archive.addfile(info)
            else:
                content = body if isinstance(body, bytes) else body.encode("utf-8")
                info.size = len(content)
                archive.addfile(info, io.BytesIO(content))
    return path


@pytest.mark.parametrize("empty_name", [name for name, _, _ in CORE_ENTRIES])
def test_core_archive_rejects_an_empty_required_file(tmp_path: Path, empty_name: str) -> None:
    entries = [
        (name, kind, b"" if name == empty_name else body)
        for name, kind, body in CORE_ENTRIES
    ]
    path = _archive(tmp_path / "core.tar.xz", entries)

    with pytest.raises(ValueError, match="empty") as error:
        validate_entries(path, "core")

    assert empty_name in str(error.value)


@pytest.mark.parametrize("required_name", [name for name, _, _ in CORE_ENTRIES])
def test_core_archive_rejects_a_directory_in_place_of_a_required_file(
        tmp_path: Path, required_name: str) -> None:
    entries = [
        (name, "dir" if name == required_name else kind, b"" if name == required_name else body)
        for name, kind, body in CORE_ENTRIES
    ]
    path = _archive(tmp_path / "core.tar.xz", entries)

    with pytest.raises(ValueError, match="missing") as error:
        validate_entries(path, "core")

    assert required_name in str(error.value)


@pytest.mark.parametrize(("destination", "entries"), [
    ("models/selector", MODEL_ENTRIES),
    ("models/prefilter", MODEL_ENTRIES),
    ("models/stt", STT_ENTRIES),
])
def test_model_destinations_accept_their_required_files(
        tmp_path: Path, destination: str, entries: list[tuple[str, str, bytes]]) -> None:
    path = _archive(tmp_path / "model.tar.xz", entries)

    validate_entries(path, destination)


@pytest.mark.parametrize(("destination", "entries", "missing"), [
    ("models/selector", MODEL_ENTRIES, "config.json"),
    ("models/selector", MODEL_ENTRIES, "model.safetensors"),
    ("models/prefilter", MODEL_ENTRIES, "config.json"),
    ("models/stt", STT_ENTRIES, "packed.json"),
])
def test_model_archives_reject_a_missing_required_file(
        tmp_path: Path, destination: str, entries: list[tuple[str, str, bytes]], missing: str) -> None:
    filtered = [entry for entry in entries if entry[0] != missing]
    path = _archive(tmp_path / "model.tar.xz", filtered)

    with pytest.raises(ValueError, match="missing") as error:
        validate_entries(path, destination)

    assert missing in str(error.value)


@pytest.mark.parametrize(("destination", "entries", "empty_name"), [
    ("models/selector", MODEL_ENTRIES, "config.json"),
    ("models/prefilter", MODEL_ENTRIES, "model.safetensors"),
    ("models/stt", STT_ENTRIES, "packed.json"),
])
def test_model_archives_reject_an_empty_required_file(
        tmp_path: Path, destination: str, entries: list[tuple[str, str, bytes]], empty_name: str) -> None:
    replaced = [
        (name, kind, b"" if name == empty_name else body)
        for name, kind, body in entries
    ]
    path = _archive(tmp_path / "model.tar.xz", replaced)

    with pytest.raises(ValueError, match="empty") as error:
        validate_entries(path, destination)

    assert empty_name in str(error.value)


def test_model_archive_rejects_a_directory_in_place_of_a_required_file(tmp_path: Path) -> None:
    entries = [("config.json", "dir", b""), ("model.safetensors", "file", b"weights")]
    path = _archive(tmp_path / "model.tar.xz", entries)

    with pytest.raises(ValueError, match="missing") as error:
        validate_entries(path, "models/selector")

    assert "config.json" in str(error.value)


def test_runtime_interpreter_must_be_executable(tmp_path: Path) -> None:
    path = _archive(tmp_path / "runtime.tar.xz", [("bin/python3", "file", b"python")])

    with pytest.raises(ValueError, match="non-executable"):
        validate_entries(path, "runtime")


def test_runtime_interpreter_must_be_nonempty(tmp_path: Path) -> None:
    path = _archive(tmp_path / "runtime.tar.xz", [("bin/python3", "executable", b"")])

    with pytest.raises(ValueError, match="empty"):
        validate_entries(path, "runtime")


@pytest.mark.parametrize(("target_kind", "target_body", "reason"), [
    ("file", b"python", "non-executable"),
    ("executable", b"", "empty"),
])
def test_runtime_interpreter_link_target_must_be_executable_and_nonempty(
        tmp_path: Path, target_kind: str, target_body: bytes, reason: str) -> None:
    entries = [
        ("bin/python3.12", target_kind, target_body),
        ("bin/python3", "symlink", "python3.12"),
    ]
    path = _archive(tmp_path / "runtime.tar.xz", entries)

    with pytest.raises(ValueError, match=reason):
        validate_entries(path, "runtime")


def test_other_model_destination_accepts_nonempty_contents(tmp_path: Path) -> None:
    path = _archive(tmp_path / "extra.tar.xz", [("weights.bin", "file", b"weights")])

    validate_entries(path, "models/extra")
    validate_entries(path, "models/custom-model_1.0+test")


def test_other_model_destination_rejects_a_directory_only_archive(tmp_path: Path) -> None:
    path = _archive(tmp_path / "extra.tar.xz", [("weights", "dir", b"")])

    with pytest.raises(ValueError, match="no files"):
        validate_entries(path, "models/extra")


@pytest.mark.parametrize("destination", [
    "models/.hidden",
    "models/-bad",
    "models/extra space",
    "models/selector/child",
])
def test_invalid_model_destinations_are_refused(tmp_path: Path, destination: str) -> None:
    path = _archive(tmp_path / "extra.tar.xz", [("weights.bin", "file", b"weights")])

    with pytest.raises(ValueError, match="unsupported payload destination"):
        validate_entries(path, destination)
