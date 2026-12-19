import hashlib
import json
from pathlib import Path

import pytest

from tools.packaging import build_manifest, verification


RELEASE = "0.2.0"
RUNTIME = "runtime-0f0f0f0f0f0f-macos-arm64.tar.xz"
CORE = "core-0.2.0.tar.xz"
DMG = "Freefall-0.2.0.dmg"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _manifest(folder: Path) -> dict:
    def item(identifier: str, url: str, sha: str, size: int) -> dict:
        return {"id": identifier, "kind": "archive", "url": url, "sha256": sha, "bytes": size,
                "unpack_to": identifier, "required": True, "title": {"en": "Title", "es": "Titulo"}}

    return {"version": 1, "release": RELEASE, "items": [
        item("runtime", RUNTIME, _digest(folder / RUNTIME), (folder / RUNTIME).stat().st_size),
        item("core", CORE, _digest(folder / CORE), (folder / CORE).stat().st_size),
        item("models/selector", "https://example.com/selector.tar.xz", "a" * 64, 20),
    ]}


def _write_checksums(folder: Path, names: tuple[str, ...] = (verification.MANIFEST, RUNTIME, CORE, DMG)) -> None:
    (folder / verification.CHECKSUMS).write_text("".join(f"{_digest(folder / name)}  {name}\n" for name in names))


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    for name in (RUNTIME, CORE, DMG):
        (tmp_path / name).write_bytes(name.encode())
    (tmp_path / verification.MANIFEST).write_text(json.dumps(_manifest(tmp_path)))
    _write_checksums(tmp_path)
    return tmp_path


def _write_manifest(folder: Path, document: dict[str, object]) -> None:
    (folder / verification.MANIFEST).write_text(json.dumps(document))
    _write_checksums(folder)


@pytest.mark.parametrize("field,value", [
    ("kind", None), ("kind", "file"), ("required", False), ("required", 1),
    ("id", ""), ("unpack_to", "models/runtime"), ("bytes", True),
    ("title", {"en": "Engine"}), ("sha256", "z" * 64),
])
def test_invalid_runtime_schema_is_rejected(folder: Path, field: str, value: object) -> None:
    document = _manifest(folder)
    document["items"][0][field] = value
    _write_manifest(folder, document)

    assert verification.release_problems(str(folder), RELEASE)


@pytest.mark.parametrize("field", ["id", "kind", "url", "sha256", "bytes", "unpack_to", "required", "title"])
def test_missing_setup_fields_are_rejected(folder: Path, field: str) -> None:
    document = _manifest(folder)
    del document["items"][0][field]
    _write_manifest(folder, document)

    assert verification.release_problems(str(folder), RELEASE)


@pytest.mark.parametrize("url", ["../outside", "/absolute", "./runtime", "https://example.com/a?x=1"])
def test_invalid_manifest_addresses_are_rejected(folder: Path, url: str) -> None:
    document = _manifest(folder)
    document["items"][2]["url"] = url
    _write_manifest(folder, document)

    assert verification.release_problems(str(folder), RELEASE)


def test_duplicate_manifest_items_are_rejected(folder: Path) -> None:
    document = _manifest(folder)
    document["items"].append(document["items"][0].copy())
    _write_manifest(folder, document)

    assert verification.release_problems(str(folder), RELEASE)


@pytest.mark.parametrize("destination", ["models/SELECTOR", "models/selector/child", "../outside"])
def test_overlapping_or_unsafe_destinations_are_rejected(folder: Path, destination: str) -> None:
    document = _manifest(folder)
    extra = document["items"][2].copy()
    extra.update({"id": "other", "unpack_to": destination})
    document["items"].append(extra)
    _write_manifest(folder, document)

    assert verification.release_problems(str(folder), RELEASE)


def test_an_engine_archive_cannot_be_referenced_by_an_extra_item(folder: Path) -> None:
    document = _manifest(folder)
    document["items"][2].update({"url": RUNTIME, "sha256": _digest(folder / RUNTIME),
                                 "bytes": (folder / RUNTIME).stat().st_size})
    _write_manifest(folder, document)

    assert verification.release_problems(str(folder), RELEASE)


def test_builder_runtime_and_core_items_are_accepted(folder: Path) -> None:
    document = _manifest(folder)
    document["items"][:2] = [build_manifest.runtime_item(str(folder)), build_manifest.core_item(str(folder), RELEASE)]
    _write_manifest(folder, document)

    assert verification.release_problems(str(folder), RELEASE) == []


@pytest.mark.parametrize("line", [
    "0" * 64 + "  manifest.json", "invalid line", "z" * 64 + "  extra",
    "0" * 64 + "  ../outside", "0" * 64 + "  /absolute", "0" * 64 + "  extra trailing",
])
def test_duplicate_or_malformed_checksum_entries_are_rejected(folder: Path, line: str) -> None:
    checksum = folder / verification.CHECKSUMS
    checksum.write_text(line + "\n" + checksum.read_text())

    assert verification.release_problems(str(folder), RELEASE)


@pytest.mark.parametrize("name", [verification.MANIFEST, verification.CHECKSUMS, RUNTIME, CORE, DMG])
def test_symlinked_release_files_are_rejected(folder: Path, name: str) -> None:
    path = folder / name
    target = folder / "target"
    path.rename(target)
    path.symlink_to(target)

    assert verification.release_problems(str(folder), RELEASE)


def test_a_local_model_directory_is_not_read_as_an_archive(folder: Path) -> None:
    (folder / "model.tar.xz").mkdir()
    document = _manifest(folder)
    document["items"][2]["url"] = "model.tar.xz"
    _write_manifest(folder, document)

    assert verification.release_problems(str(folder), RELEASE)


def test_unexpected_checksum_file_is_rejected(folder: Path) -> None:
    (folder / "extra").write_text("extra")
    _write_checksums(folder, (verification.MANIFEST, RUNTIME, CORE, DMG, "extra"))

    assert verification.release_problems(str(folder), RELEASE)
