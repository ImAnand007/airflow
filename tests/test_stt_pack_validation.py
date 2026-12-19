from __future__ import annotations

import json
from pathlib import Path

import pytest

from transcription import parakeet, packed
from transcription.local import MODEL_CONFIG_FILE, MODEL_WEIGHTS_FILE, resolve_model_source

REPOSITORY = "mlx-community/parakeet-tdt-0.6b-v3"


class CacheLookup:
    def __init__(self, folder: str) -> None:
        self.folder = folder

    def __call__(self, name: str, /, *, local_files_only: bool) -> str:
        assert local_files_only
        return self.folder


def write_model_files(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / MODEL_CONFIG_FILE).write_text("{}")
    (folder / MODEL_WEIGHTS_FILE).write_bytes(b"weights")
    return folder


def write_pack(folder: Path, bits: int = 8) -> Path:
    write_model_files(folder)
    marker = {"bits": bits, "group_size": 64, "source": "parakeet-tdt-0.6b-v3"}
    (folder / packed.MARKER_FILE).write_text(json.dumps(marker))
    return folder


def use_pack_at(monkeypatch, folder: Path) -> None:
    monkeypatch.setattr("runtime.models.path", lambda name: str(folder) if name == "stt" else None)


def test_a_complete_pack_is_used_at_matching_bits(tmp_path: Path, monkeypatch) -> None:
    folder = write_pack(tmp_path / "stt")
    use_pack_at(monkeypatch, folder)

    assert parakeet.packed_folder(8) == str(folder)


@pytest.mark.parametrize("filename", [MODEL_CONFIG_FILE, MODEL_WEIGHTS_FILE])
def test_a_pack_missing_an_expected_file_is_not_used(
    tmp_path: Path, monkeypatch, filename: str
) -> None:
    folder = write_pack(tmp_path / "stt")
    (folder / filename).unlink()
    use_pack_at(monkeypatch, folder)

    assert parakeet.packed_folder(8) is None


@pytest.mark.parametrize("filename", [MODEL_CONFIG_FILE, MODEL_WEIGHTS_FILE])
def test_a_pack_with_an_empty_expected_file_is_not_used(
    tmp_path: Path, monkeypatch, filename: str
) -> None:
    folder = write_pack(tmp_path / "stt")
    (folder / filename).write_bytes(b"")
    use_pack_at(monkeypatch, folder)

    assert parakeet.packed_folder(8) is None


@pytest.mark.parametrize("filename", [MODEL_CONFIG_FILE, MODEL_WEIGHTS_FILE])
def test_a_pack_with_a_directory_in_place_of_an_expected_file_is_not_used(
    tmp_path: Path, monkeypatch, filename: str
) -> None:
    folder = write_pack(tmp_path / "stt")
    target = folder / filename
    target.unlink()
    target.mkdir()
    use_pack_at(monkeypatch, folder)

    assert parakeet.packed_folder(8) is None


def test_a_pack_without_a_marker_is_not_used(tmp_path: Path, monkeypatch) -> None:
    folder = write_pack(tmp_path / "stt")
    (folder / packed.MARKER_FILE).unlink()
    use_pack_at(monkeypatch, folder)

    assert parakeet.packed_folder(8) is None


def test_a_pack_made_for_other_bits_is_not_used(tmp_path: Path, monkeypatch) -> None:
    folder = write_pack(tmp_path / "stt", bits=8)
    use_pack_at(monkeypatch, folder)

    assert parakeet.packed_folder(4) is None


def test_a_malformed_marker_is_not_used(tmp_path: Path, monkeypatch) -> None:
    folder = write_pack(tmp_path / "stt")
    (folder / packed.MARKER_FILE).write_text('["not a marker"]')
    use_pack_at(monkeypatch, folder)

    assert parakeet.packed_folder(8) is None


def test_an_incomplete_pack_falls_back_to_the_local_cache(tmp_path: Path, monkeypatch) -> None:
    folder = write_pack(tmp_path / "stt")
    (folder / MODEL_WEIGHTS_FILE).unlink()
    use_pack_at(monkeypatch, folder)
    snapshot = write_model_files(tmp_path / "cache")

    assert parakeet.packed_folder(8) is None
    assert resolve_model_source(REPOSITORY, CacheLookup(str(snapshot))) == str(snapshot)
