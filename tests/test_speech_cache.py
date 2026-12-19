from __future__ import annotations

import os
from pathlib import Path

import pytest

from transcription.local import (
    MODEL_CONFIG_FILE,
    MODEL_WEIGHTS_FILE,
    LocalModelUnavailable,
    is_hugging_face_offline,
    resolve_model_source,
)

SPEECH_REPOSITORY = "example/speech-model"


class RecordingLookup:
    def __init__(self, folder: str | None = None, error: Exception | None = None) -> None:
        self.folder = folder
        self.error = error
        self.calls: list[tuple[str, bool]] = []

    def __call__(self, name: str, /, *, local_files_only: bool) -> str:
        self.calls.append((name, local_files_only))

        if self.error is not None:
            raise self.error

        if self.folder is None:
            raise AssertionError("lookup returned no folder")

        return self.folder


def write_complete_model(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / MODEL_CONFIG_FILE).write_bytes(b"{}")
    (folder / MODEL_WEIGHTS_FILE).write_bytes(b"weights")

    return folder


def test_explicit_existing_directory_is_used_without_cache_lookup(tmp_path: Path) -> None:
    folder = tmp_path / "local-model"
    folder.mkdir()
    lookup = RecordingLookup(error=AssertionError("cache lookup must not run"))

    source = resolve_model_source(str(folder), lookup)

    assert source == str(folder)
    assert lookup.calls == []


def test_explicit_existing_directory_is_used_when_offline(tmp_path: Path) -> None:
    folder = tmp_path / "local-model"
    folder.mkdir()
    lookup = RecordingLookup(error=AssertionError("cache lookup must not run"))

    source = resolve_model_source(str(folder), lookup, is_offline=True)

    assert source == str(folder)
    assert lookup.calls == []


def test_complete_cached_snapshot_is_used_before_repository_loading(tmp_path: Path) -> None:
    snapshot = write_complete_model(tmp_path / "snapshot")
    lookup = RecordingLookup(str(snapshot))

    source = resolve_model_source(SPEECH_REPOSITORY, lookup)

    assert source == str(snapshot)
    assert lookup.calls == [(SPEECH_REPOSITORY, True)]


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        (MODEL_CONFIG_FILE, None),
        (MODEL_WEIGHTS_FILE, None),
        (MODEL_CONFIG_FILE, b""),
        (MODEL_WEIGHTS_FILE, b""),
    ],
)
def test_incomplete_cached_snapshot_falls_back_to_the_configured_name(
    tmp_path: Path,
    filename: str,
    content: bytes | None,
) -> None:
    snapshot = write_complete_model(tmp_path / "snapshot")
    target = snapshot / filename

    if content is None:
        target.unlink()
    else:
        target.write_bytes(content)

    source = resolve_model_source(SPEECH_REPOSITORY, RecordingLookup(str(snapshot)))

    assert source == SPEECH_REPOSITORY


@pytest.mark.parametrize("filename", [MODEL_CONFIG_FILE, MODEL_WEIGHTS_FILE])
def test_cached_snapshot_rejects_directories_in_place_of_model_files(
    tmp_path: Path,
    filename: str,
) -> None:
    snapshot = write_complete_model(tmp_path / "snapshot")
    target = snapshot / filename
    target.unlink()
    target.mkdir()

    source = resolve_model_source(SPEECH_REPOSITORY, RecordingLookup(str(snapshot)))

    assert source == SPEECH_REPOSITORY


def test_cached_snapshot_symlinks_to_nonempty_files_are_complete(tmp_path: Path) -> None:
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    blobs = tmp_path / "blobs"
    blobs.mkdir()

    for filename in (MODEL_CONFIG_FILE, MODEL_WEIGHTS_FILE):
        blob = blobs / filename
        blob.write_bytes(b"content")
        try:
            (snapshot / filename).symlink_to(os.path.relpath(blob, snapshot))
        except (OSError, NotImplementedError):
            pytest.skip("symbolic links are unavailable")

    source = resolve_model_source(SPEECH_REPOSITORY, RecordingLookup(str(snapshot)))

    assert source == str(snapshot)


def test_cached_snapshot_broken_symlink_is_incomplete(tmp_path: Path) -> None:
    snapshot = write_complete_model(tmp_path / "snapshot")
    weights = snapshot / MODEL_WEIGHTS_FILE
    weights.unlink()
    try:
        weights.symlink_to(tmp_path / "missing-weights")
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are unavailable")

    source = resolve_model_source(SPEECH_REPOSITORY, RecordingLookup(str(snapshot)))

    assert source == SPEECH_REPOSITORY


def test_missing_cache_preserves_the_online_configured_name() -> None:
    lookup = RecordingLookup(error=FileNotFoundError(SPEECH_REPOSITORY))

    source = resolve_model_source(SPEECH_REPOSITORY, lookup)

    assert source == SPEECH_REPOSITORY
    assert lookup.calls == [(SPEECH_REPOSITORY, True)]


def test_cache_lookup_returning_a_missing_folder_falls_back_online(tmp_path: Path) -> None:
    lookup = RecordingLookup(str(tmp_path / "missing"))

    source = resolve_model_source(SPEECH_REPOSITORY, lookup)

    assert source == SPEECH_REPOSITORY


def test_offline_missing_cache_raises_an_actionable_local_error() -> None:
    lookup = RecordingLookup(error=FileNotFoundError(SPEECH_REPOSITORY))

    with pytest.raises(LocalModelUnavailable) as raised:
        resolve_model_source(SPEECH_REPOSITORY, lookup, is_offline=True)

    message = str(raised.value)
    assert SPEECH_REPOSITORY in message
    assert "HF_HUB_OFFLINE=1" in message
    assert "packed" in message
    assert lookup.calls == [(SPEECH_REPOSITORY, True)]


def test_offline_incomplete_cache_raises_instead_of_using_the_snapshot(tmp_path: Path) -> None:
    snapshot = write_complete_model(tmp_path / "snapshot")
    (snapshot / MODEL_WEIGHTS_FILE).write_bytes(b"")
    lookup = RecordingLookup(str(snapshot))

    with pytest.raises(LocalModelUnavailable):
        resolve_model_source(SPEECH_REPOSITORY, lookup, is_offline=True)


def test_offline_complete_cache_is_used_without_repository_loading(tmp_path: Path) -> None:
    snapshot = write_complete_model(tmp_path / "snapshot")

    source = resolve_model_source(SPEECH_REPOSITORY, RecordingLookup(str(snapshot)), is_offline=True)

    assert source == str(snapshot)


@pytest.mark.parametrize(
    ("setting", "expected"),
    [
        ("1", True),
        ("on", True),
        ("YES", True),
        ("TRUE", True),
        ("0", False),
        ("", False),
        (None, False),
    ],
)
def test_hugging_face_offline_reads_the_standard_environment_setting(
    setting: str | None,
    expected: bool,
) -> None:
    environment = {} if setting is None else {"HF_HUB_OFFLINE": setting}

    assert is_hugging_face_offline(environment) is expected
