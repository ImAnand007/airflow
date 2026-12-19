from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.packaging import build_manifest

RUNTIME_ARCHIVE = "runtime-0123456789ab-macos-arm64.tar.xz"
CORE_ARCHIVE = "core-0.2.0.tar.xz"
NO_TORCH_MODEL = "CohereLabs/cohere-transcribe-2.0-nano"
NO_TORCH_SLUG = "cohere-transcribe-2.0-nano"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def release(tmp_path: Path) -> dict[str, Path]:
    root = tmp_path / "project"
    write(root / "data" / "models.lock.json",
          json.dumps({"models": {"selector": {"files": {}}, "prefilter": {"files": {}}}}))
    write(root / "data" / "stt.yaml",
          "multilingual:\n  model: mlx-community/parakeet-tdt-0.6b-v3\n"
          "last_resort:\n  model: mlx-community/whisper-large-v3-turbo\n"
          "second_hearing:\n  engine: per_language\n  no_torch:\n"
          f"    model: {NO_TORCH_MODEL}\n")
    write(root / "data" / "lang" / "es.yaml", "stt:\n  model: moonshine-ai/moonshine-streaming-tiny-es\n")
    write(root / "data" / "lang" / "en.yaml", "stt:\n  model: sahilmahendrakar/Earlybird-29M\n")

    folder = tmp_path / "release"
    folder.mkdir()
    names = (RUNTIME_ARCHIVE, CORE_ARCHIVE, "selector-aaaaaaaa.tar.xz",
             "prefilter-bbbbbbbb.tar.xz", "parakeet-tdt-0.6b-v3-cccccccc.tar.xz")
    for name in names:
        (folder / name).write_bytes(b"archive of " + name.encode())

    return {"root": root, "folder": folder}


def test_the_second_hearing_no_torch_model_is_discovered_as_optional(release: dict[str, Path]) -> None:
    models = build_manifest.public_models(str(release["root"]))

    assert models[NO_TORCH_MODEL] is False


def test_configured_speech_models_keep_their_required_flags(release: dict[str, Path]) -> None:
    models = build_manifest.public_models(str(release["root"]))

    assert models["mlx-community/parakeet-tdt-0.6b-v3"] is True
    assert models["mlx-community/whisper-large-v3-turbo"] is False
    assert models["moonshine-ai/moonshine-streaming-tiny-es"] is False
    assert models["sahilmahendrakar/Earlybird-29M"] is False
    assert models[NO_TORCH_MODEL] is False


def test_a_missing_no_torch_archive_does_not_block_the_release(release: dict[str, Path]) -> None:
    document = build_manifest.build_manifest(str(release["root"]), str(release["folder"]), "0.2.0")
    by_id = {item["id"]: item for item in document["items"]}

    assert f"models/{NO_TORCH_SLUG}" not in by_id
    assert by_id["models/parakeet-tdt-0.6b-v3"]["required"] is True
    assert not any(release["folder"].glob(f"{NO_TORCH_SLUG}*"))


def test_a_present_no_torch_archive_is_listed_as_optional(release: dict[str, Path]) -> None:
    archive = release["folder"] / f"{NO_TORCH_SLUG}-dddddddd.tar.xz"
    archive.write_bytes(b"optional no torch model")

    document = build_manifest.build_manifest(str(release["root"]), str(release["folder"]), "0.2.0")
    item = next(entry for entry in document["items"] if entry["id"] == f"models/{NO_TORCH_SLUG}")

    assert item["required"] is False
    assert item["url"] == archive.name
    assert item["title"] == {"es": "La segunda escucha (Cohere)", "en": "The second hearing (Cohere)"}


def test_packed_speech_still_skips_the_published_default_but_keeps_no_torch(release: dict[str, Path]) -> None:
    write(release["root"] / "data" / "models.lock.json",
          json.dumps({"models": {"selector": {"files": {}}, "prefilter": {"files": {}}, "stt": {"files": {}}}}))

    slugs = [model.slug for model in build_manifest.catalogue(str(release["root"]))]

    assert "stt" in slugs
    assert "parakeet-tdt-0.6b-v3" not in slugs
    assert NO_TORCH_SLUG in slugs
