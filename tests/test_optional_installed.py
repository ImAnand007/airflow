from __future__ import annotations

import json
from pathlib import Path

import pytest

from transcription.installed import EARLYBIRD_FILES, MODEL_CONFIG_FILE, MODEL_WEIGHTS_FILE
from transcription.local import cached_model, resolve_model_source

REPOSITORY = "example/speech-model"
INSTALLED_FOLDER_NAME = "speech-model"
CACHE_FOLDER = "cached-snapshot"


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


@pytest.fixture
def models_root(tmp_path: Path) -> Path:
    return tmp_path / "models"


def write_files(folder: Path, filenames: tuple[str, ...]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for filename in filenames:
        path = folder / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"content")

    return folder


def write_complete_model(folder: Path, weights_filename: str = MODEL_WEIGHTS_FILE) -> Path:
    return write_files(folder, (MODEL_CONFIG_FILE, weights_filename))


def assert_lookup_is_used(lookup: RecordingLookup, models_root: Path, name: str = REPOSITORY) -> None:
    assert cached_model(name, lookup, installed_root=str(models_root)) == lookup.folder
    assert lookup.calls == [(name, True)]


def test_an_explicit_lookup_does_not_probe_the_default_installed_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    default_root = tmp_path / "default-models"
    write_complete_model(default_root / INSTALLED_FOLDER_NAME)
    monkeypatch.setenv("FREEFALL_MODELS", str(default_root))
    lookup = RecordingLookup(CACHE_FOLDER)

    assert cached_model(REPOSITORY, lookup) == lookup.folder
    assert lookup.calls == [(REPOSITORY, True)]


@pytest.mark.parametrize("name", [REPOSITORY, INSTALLED_FOLDER_NAME])
def test_a_complete_installed_folder_is_used_before_the_cache_lookup(models_root: Path, name: str) -> None:
    installed = write_complete_model(models_root / INSTALLED_FOLDER_NAME)
    lookup = RecordingLookup(CACHE_FOLDER)

    source = cached_model(name, lookup, installed_root=str(models_root))

    assert source == str(installed)
    assert lookup.calls == []


def test_an_installed_folder_is_used_without_the_default_hub_lookup(models_root: Path) -> None:
    installed = write_complete_model(models_root / INSTALLED_FOLDER_NAME)

    assert cached_model(REPOSITORY, installed_root=str(models_root)) == str(installed)


def test_an_installed_folder_with_earlybird_layout_is_complete(models_root: Path) -> None:
    installed = write_files(models_root / "Earlybird-29M", EARLYBIRD_FILES)
    lookup = RecordingLookup(CACHE_FOLDER)

    source = cached_model("sahilmahendrakar/Earlybird-29M", lookup, installed_root=str(models_root))

    assert source == str(installed)
    assert lookup.calls == []


def test_a_missing_installed_folder_falls_back_to_the_cache_lookup(models_root: Path) -> None:
    lookup = RecordingLookup(CACHE_FOLDER)

    assert_lookup_is_used(lookup, models_root)


@pytest.mark.parametrize("filename", [MODEL_CONFIG_FILE, MODEL_WEIGHTS_FILE])
def test_an_installed_folder_missing_a_required_file_falls_back_to_the_cache_lookup(
    models_root: Path, filename: str
) -> None:
    installed = write_complete_model(models_root / INSTALLED_FOLDER_NAME)
    (installed / filename).unlink()
    lookup = RecordingLookup(CACHE_FOLDER)

    assert_lookup_is_used(lookup, models_root)


@pytest.mark.parametrize("filename", [MODEL_CONFIG_FILE, MODEL_WEIGHTS_FILE])
def test_an_installed_folder_with_an_empty_required_file_falls_back_to_the_cache_lookup(
    models_root: Path, filename: str
) -> None:
    installed = write_complete_model(models_root / INSTALLED_FOLDER_NAME)
    (installed / filename).write_bytes(b"")
    lookup = RecordingLookup(CACHE_FOLDER)

    assert_lookup_is_used(lookup, models_root)


@pytest.mark.parametrize("filename", [MODEL_CONFIG_FILE, MODEL_WEIGHTS_FILE])
def test_an_installed_folder_with_a_directory_in_place_of_a_model_file_falls_back_to_cache(
    models_root: Path, filename: str
) -> None:
    installed = write_complete_model(models_root / INSTALLED_FOLDER_NAME)
    target = installed / filename
    target.unlink()
    target.mkdir()
    lookup = RecordingLookup(CACHE_FOLDER)

    assert_lookup_is_used(lookup, models_root)


def test_an_installed_folder_with_a_partial_download_falls_back_to_the_cache_lookup(models_root: Path) -> None:
    installed = write_complete_model(models_root / INSTALLED_FOLDER_NAME)
    (installed / f"{MODEL_WEIGHTS_FILE}.part").write_bytes(b"partial")
    lookup = RecordingLookup(CACHE_FOLDER)

    assert_lookup_is_used(lookup, models_root)


def test_an_installed_folder_with_earlybird_incomplete_layout_falls_back_to_cache(models_root: Path) -> None:
    installed = write_complete_model(models_root / "Earlybird-29M")
    lookup = RecordingLookup(CACHE_FOLDER)

    assert_lookup_is_used(lookup, models_root, "sahilmahendrakar/Earlybird-29M")


def test_a_sharded_installed_folder_is_complete_when_every_shard_exists(models_root: Path) -> None:
    installed = write_files(models_root / INSTALLED_FOLDER_NAME, (MODEL_CONFIG_FILE,))
    index = {"weight_map": {"layer": "model-00001.safetensors"}}
    (installed / "model.safetensors.index.json").write_text(json.dumps(index), encoding="utf-8")
    write_files(installed, ("model-00001.safetensors",))
    lookup = RecordingLookup(CACHE_FOLDER)

    source = cached_model(REPOSITORY, lookup, installed_root=str(models_root))

    assert source == str(installed)
    assert lookup.calls == []


def test_a_sharded_installed_folder_with_a_missing_shard_falls_back_to_cache(models_root: Path) -> None:
    installed = write_files(models_root / INSTALLED_FOLDER_NAME, (MODEL_CONFIG_FILE,))
    index = {"weight_map": {"layer": "model-00001.safetensors"}}
    (installed / "model.safetensors.index.json").write_text(json.dumps(index), encoding="utf-8")
    lookup = RecordingLookup(CACHE_FOLDER)

    assert_lookup_is_used(lookup, models_root)


def test_a_sharded_installed_folder_cannot_reference_a_file_outside_the_folder(models_root: Path) -> None:
    installed = write_files(models_root / INSTALLED_FOLDER_NAME, (MODEL_CONFIG_FILE,))
    outside = models_root.parent / "outside.safetensors"
    outside.write_bytes(b"outside")
    index = {"weight_map": {"layer": "../outside.safetensors"}}
    (installed / "model.safetensors.index.json").write_text(json.dumps(index), encoding="utf-8")
    lookup = RecordingLookup(CACHE_FOLDER)

    assert_lookup_is_used(lookup, models_root)


@pytest.mark.parametrize(
    "name",
    [
        "../speech-model",
        "owner/../speech-model",
        "owner/speech-model/extra",
        "/speech-model",
        "owner//speech-model",
        "owner/speech-model/",
        "owner\\..\\speech-model",
        ".",
        "..",
        "",
    ],
)
def test_a_repository_name_that_could_traverse_falls_back_to_the_cache_lookup(
    models_root: Path, name: str
) -> None:
    installed = write_complete_model(models_root / INSTALLED_FOLDER_NAME)
    write_complete_model(models_root.parent / INSTALLED_FOLDER_NAME)
    lookup = RecordingLookup(CACHE_FOLDER)

    assert cached_model(name, lookup, installed_root=str(models_root)) == lookup.folder
    assert lookup.calls == [(name, True)]
    assert installed.is_dir()


@pytest.mark.parametrize("name", ["selector", "prefilter", "stt", "owner/selector", "owner/Prefilter", "owner/STT"])
def test_a_repository_name_that_collides_with_a_reserved_folder_falls_back_to_cache(
    models_root: Path, name: str
) -> None:
    write_complete_model(models_root / "selector")
    write_complete_model(models_root / "prefilter")
    write_complete_model(models_root / "stt")
    lookup = RecordingLookup(CACHE_FOLDER)

    assert cached_model(name, lookup, installed_root=str(models_root)) == lookup.folder
    assert lookup.calls == [(name, True)]


def test_a_symlinked_installed_folder_outside_the_models_home_falls_back_to_cache(
    models_root: Path, tmp_path: Path
) -> None:
    outside = write_complete_model(tmp_path / "outside")
    models_root.mkdir(parents=True)
    try:
        (models_root / INSTALLED_FOLDER_NAME).symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are unavailable")
    lookup = RecordingLookup(CACHE_FOLDER)

    assert_lookup_is_used(lookup, models_root)


def test_a_symlinked_weight_file_outside_the_installed_folder_falls_back_to_cache(
    models_root: Path, tmp_path: Path
) -> None:
    installed = write_files(models_root / INSTALLED_FOLDER_NAME, (MODEL_CONFIG_FILE,))
    outside_weights = tmp_path / "outside-weights.safetensors"
    outside_weights.write_bytes(b"outside")
    try:
        (installed / MODEL_WEIGHTS_FILE).symlink_to(outside_weights)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are unavailable")
    lookup = RecordingLookup(CACHE_FOLDER)

    assert_lookup_is_used(lookup, models_root)


def test_a_broken_symlinked_weight_file_falls_back_to_cache(models_root: Path) -> None:
    installed = write_files(models_root / INSTALLED_FOLDER_NAME, (MODEL_CONFIG_FILE,))
    try:
        (installed / MODEL_WEIGHTS_FILE).symlink_to(installed / "missing-weights")
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are unavailable")
    lookup = RecordingLookup(CACHE_FOLDER)

    assert_lookup_is_used(lookup, models_root)


def test_primary_model_resolution_does_not_use_optional_installed_folders(
    models_root: Path, tmp_path: Path
) -> None:
    repository = "mlx-community/parakeet-tdt-0.6b-v3"
    write_complete_model(models_root / "parakeet-tdt-0.6b-v3")
    cached = write_complete_model(tmp_path / "cached-parakeet")
    lookup = RecordingLookup(str(cached))

    source = resolve_model_source(repository, lookup)

    assert source == str(cached)
    assert lookup.calls == [(repository, True)]


def test_an_invalid_installed_folder_still_surfaces_the_cache_lookup_error(models_root: Path) -> None:
    installed = write_files(models_root / INSTALLED_FOLDER_NAME, (MODEL_CONFIG_FILE,))
    lookup = RecordingLookup(error=FileNotFoundError(REPOSITORY))

    with pytest.raises(FileNotFoundError):
        cached_model(REPOSITORY, lookup, installed_root=str(models_root))

    assert installed.is_dir()
    assert lookup.calls == [(REPOSITORY, True)]
