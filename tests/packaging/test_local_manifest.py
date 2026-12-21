from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path

import pytest

from tools.packaging import build_manifest
from tools.packaging.payload import validate_payload

RELEASE = "0.2.0"
RUNTIME_ARCHIVE = "runtime-0123456789ab-macos-arm64.tar.xz"
CORE_ARCHIVE = "core-0.2.0.tar.xz"
MODEL_ARCHIVES = {
    "models/selector": "selector-aaaaaaaa.tar.xz",
    "models/prefilter": "prefilter-bbbbbbbb.tar.xz",
    "models/stt": "stt-cccccccc.tar.xz",
}
PUBLISHED_BASE = "https://github.com/owner/repo/releases/download/models-v1"
REGULAR = 0o644
EXECUTABLE = 0o755


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def published_items() -> list[dict[str, object]]:
    return [{
        "id": "models/selector",
        "kind": "archive",
        "url": f"{PUBLISHED_BASE}/selector-aaaaaaaa.tar.xz",
        "sha256": "a" * 64,
        "bytes": 12,
        "unpack_to": "models/selector",
        "required": True,
        "title": {"es": "El selector", "en": "The selector"},
    }]


def archive_entries(identifier: str) -> dict[str, tuple[bytes, int]]:
    if identifier == "runtime":
        return {"bin/python3": (b"python", EXECUTABLE)}
    if identifier == "core":
        return {
            "runtime/server.py": (b"server", REGULAR),
            "VERSION": (f"{RELEASE}\n".encode(), REGULAR),
            "data/models.lock.json": (b"{}\n", REGULAR),
        }
    entries = {
        "config.json": (b"config", REGULAR),
        "model.safetensors": (b"weights", REGULAR),
    }
    if identifier == "models/stt":
        entries["packed.json"] = (b"packed", REGULAR)
    return entries


def write_archive(path: Path, entries: dict[str, tuple[bytes, int]]) -> None:
    with tarfile.open(path, "w:xz", format=tarfile.PAX_FORMAT) as archive:
        for name, (body, mode) in entries.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(body), mode
            archive.addfile(info, io.BytesIO(body))


def write_model_folder(models_folder: Path, slug: str) -> None:
    source = models_folder / slug
    write_text(source / "config.json", json.dumps({"slug": slug}))
    write_text(source / "model.safetensors", "weights")
    if slug == "stt":
        write_text(source / "packed.json", "packed")


@pytest.fixture
def release(tmp_path: Path) -> dict[str, Path]:
    root = tmp_path / "project"
    write_text(root / "data" / "models.lock.json", json.dumps(
        {"models": {"selector": {"files": {}}, "prefilter": {"files": {}}, "stt": {"files": {}}}}))
    write_text(root / "data" / "stt.yaml",
               "multilingual:\n  model: mlx-community/parakeet-tdt-0.6b-v3\n")
    write_text(root / "data" / "models.release.json",
               json.dumps({"tag": "models-v1", "items": published_items()}))

    folder = tmp_path / "payload"
    folder.mkdir()
    write_archive(folder / RUNTIME_ARCHIVE, archive_entries("runtime"))
    write_archive(folder / CORE_ARCHIVE, archive_entries("core"))
    for identifier, name in MODEL_ARCHIVES.items():
        write_archive(folder / name, archive_entries(identifier))

    return {"root": root, "folder": folder}


def test_local_models_manifest_uses_relative_urls_when_published_models_exist(
    release: dict[str, Path],
) -> None:
    code = build_manifest.main(
        ["--folder", str(release["folder"]), "--release", RELEASE, "--local-models"],
        root=str(release["root"]),
    )

    assert code == 0
    document = json.loads((release["folder"] / "manifest.json").read_text(encoding="utf-8"))
    models = [item for item in document["items"] if item["id"].startswith("models/")]
    assert {item["id"]: item["url"] for item in models} == MODEL_ARCHIVES
    validate_payload(release["folder"], RELEASE)


def test_local_models_packs_model_folders_and_lists_relative_urls(
    release: dict[str, Path], tmp_path: Path,
) -> None:
    for name in MODEL_ARCHIVES.values():
        (release["folder"] / name).unlink()
    models_folder = tmp_path / "models"
    for identifier in MODEL_ARCHIVES:
        write_model_folder(models_folder, identifier.rsplit("/", 1)[-1])

    code = build_manifest.main(
        ["--folder", str(release["folder"]), "--release", RELEASE,
         "--models", str(models_folder), "--local-models"],
        root=str(release["root"]),
    )

    assert code == 0
    document = json.loads((release["folder"] / "manifest.json").read_text(encoding="utf-8"))
    models = [item for item in document["items"] if item["id"].startswith("models/")]
    assert {item["id"] for item in models} == set(MODEL_ARCHIVES)
    assert all("/" not in item["url"] and item["url"].endswith(".tar.xz") for item in models)
    validate_payload(release["folder"], RELEASE)


def test_a_model_folder_the_release_does_not_list_is_not_archived(
    release: dict[str, Path], tmp_path: Path,
) -> None:
    for name in MODEL_ARCHIVES.values():
        (release["folder"] / name).unlink()
    models_folder = tmp_path / "models"
    for slug in ("selector", "prefilter", "stt", "an-experiment"):
        write_model_folder(models_folder, slug)

    code = build_manifest.main(
        ["--folder", str(release["folder"]), "--release", RELEASE,
         "--models", str(models_folder), "--local-models"],
        root=str(release["root"]),
    )

    assert code == 0
    assert not list(release["folder"].glob("*an-experiment*"))


def test_local_models_fails_when_a_required_archive_is_missing(
    release: dict[str, Path], capsys: pytest.CaptureFixture[str],
) -> None:
    (release["folder"] / MODEL_ARCHIVES["models/selector"]).unlink()

    code = build_manifest.main(
        ["--folder", str(release["folder"]), "--release", RELEASE, "--local-models"],
        root=str(release["root"]),
    )

    assert code == 1
    assert "selector" in capsys.readouterr().err
    assert not (release["folder"] / "manifest.json").exists()


def test_the_default_manifest_still_uses_published_models(release: dict[str, Path]) -> None:
    code = build_manifest.main(
        ["--folder", str(release["folder"]), "--release", RELEASE],
        root=str(release["root"]),
    )

    assert code == 0
    document = json.loads((release["folder"] / "manifest.json").read_text(encoding="utf-8"))
    assert document["items"][2:] == published_items()
    assert document["items"][2]["url"].startswith("https://")
