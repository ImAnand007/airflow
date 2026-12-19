from __future__ import annotations

import hashlib
import json
import plistlib
import tarfile
from pathlib import Path

import pytest

from tools.checks.offline_fixture import build_fixture
from tools.packaging.payload import validate_payload
from tools.packaging.payload_entries import validate_entries

RELEASE = "0.2.0"
DESTINATIONS = ("runtime", "core", "models/selector", "models/prefilter", "models/stt")
ARCHIVE_MEMBERS = {
    "runtime": {"bin/python3"},
    "core": {"runtime/server.py", "VERSION", "data/models.lock.json"},
    "models/selector": {"config.json", "model.safetensors"},
    "models/prefilter": {"config.json", "model.safetensors"},
    "models/stt": {"config.json", "model.safetensors", "packed.json"},
}
INSTALLED_PATHS = (
    "runtime/bin/python3",
    "core/runtime/server.py",
    "core/VERSION",
    "core/data/models.lock.json",
    "models/selector/config.json",
    "models/selector/model.safetensors",
    "models/prefilter/config.json",
    "models/prefilter/model.safetensors",
    "models/stt/config.json",
    "models/stt/model.safetensors",
    "models/stt/packed.json",
)


def _payload(application: Path) -> Path:
    return application / "Contents" / "Resources" / "Payload"


def _manifest(payload: Path) -> dict[str, object]:
    return json.loads((payload / "manifest.json").read_text(encoding="utf-8"))


def _sizes(payload: Path) -> dict[str, int]:
    return json.loads((payload / "sizes.json").read_text(encoding="utf-8"))


def _member(archive_path: Path, name: str) -> tuple[bytes, int]:
    with tarfile.open(archive_path, "r:xz") as archive:
        member = archive.getmember(name)
        extracted = archive.extractfile(member)
        assert extracted is not None
        return extracted.read(), member.mode


def _assert_archive_digests_match(payload: Path, manifest: dict[str, object]) -> None:
    for item in manifest["items"]:
        archive_bytes = (payload / item["url"]).read_bytes()
        assert item["bytes"] == len(archive_bytes)
        assert item["sha256"] == hashlib.sha256(archive_bytes).hexdigest()


def test_build_fixture_returns_app_path_inside_existing_folder(tmp_path: Path) -> None:
    sentinel = tmp_path / "keep.txt"
    sentinel.write_text("keep", encoding="utf-8")

    application = build_fixture(tmp_path)

    assert application == tmp_path / "Freefall.app"
    assert application.is_dir()
    assert sentinel.read_text(encoding="utf-8") == "keep"


def test_info_plist_marks_the_bundled_payload_for_the_release(tmp_path: Path) -> None:
    application = build_fixture(tmp_path)

    with (application / "Contents" / "Info.plist").open("rb") as file:
        info = plistlib.load(file)

    assert info["CFBundleShortVersionString"] == RELEASE
    assert info["CFBundleVersion"] == RELEASE
    assert info["FreefallBundledPayload"] is True
    assert "FreefallSetupURL" not in info


def test_manifest_declares_exactly_the_five_required_relative_archives(tmp_path: Path) -> None:
    payload = _payload(build_fixture(tmp_path))

    manifest = _manifest(payload)

    items = manifest["items"]
    assert manifest["version"] == 1
    assert manifest["release"] == RELEASE
    assert [item["id"] for item in items] == list(DESTINATIONS)
    assert all(item["unpack_to"] == item["id"] for item in items)
    assert all(item["kind"] == "archive" and item["required"] is True for item in items)
    assert all("/" not in item["url"] and item["url"].endswith(".tar.xz") for item in items)
    assert all(item["title"]["es"] and item["title"]["en"] for item in items)
    expected_names = {"manifest.json", "sizes.json", *(item["url"] for item in items)}
    assert {path.name for path in payload.iterdir()} == expected_names


def test_fixture_passes_production_payload_validation(tmp_path: Path) -> None:
    payload = _payload(build_fixture(tmp_path))

    validate_payload(payload, RELEASE)

    _assert_archive_digests_match(payload, _manifest(payload))


def test_archives_have_required_members_and_matching_expanded_sizes(tmp_path: Path) -> None:
    payload = _payload(build_fixture(tmp_path))

    manifest = _manifest(payload)
    sizes = _sizes(payload)
    for item in manifest["items"]:
        archive_path = payload / item["url"]
        expanded = validate_entries(archive_path, item["unpack_to"])
        with tarfile.open(archive_path, "r:xz") as archive:
            names = set(archive.getnames())
        assert names == ARCHIVE_MEMBERS[item["id"]]
        assert sizes[item["unpack_to"]] == expanded
        assert expanded > 0


def test_runtime_interpreter_is_executable_and_core_version_matches_release(tmp_path: Path) -> None:
    payload = _payload(build_fixture(tmp_path))
    manifest = _manifest(payload)
    paths = {item["id"]: payload / item["url"] for item in manifest["items"]}

    interpreter, mode = _member(paths["runtime"], "bin/python3")
    version, _ = _member(paths["core"], "VERSION")

    assert interpreter and mode & 0o111
    assert version == b"0.2.0\n"


def test_archives_extract_into_the_installed_layout(tmp_path: Path) -> None:
    payload = _payload(build_fixture(tmp_path))
    manifest = _manifest(payload)
    install = tmp_path / "install"
    install.mkdir()
    for item in manifest["items"]:
        destination = install / item["unpack_to"]
        destination.mkdir(parents=True)
        with tarfile.open(payload / item["url"], "r:xz") as archive:
            archive.extractall(destination, filter="data")

    for relative_path in INSTALLED_PATHS:
        installed = install / relative_path
        assert installed.is_file() and installed.stat().st_size > 0


def test_wrong_version_only_changes_core_version(tmp_path: Path) -> None:
    valid_folder = tmp_path / "valid"
    wrong_folder = tmp_path / "wrong"
    valid_folder.mkdir()
    wrong_folder.mkdir()
    valid_payload = _payload(build_fixture(valid_folder))
    wrong_payload = _payload(build_fixture(wrong_folder, wrong_version=True))

    with pytest.raises(ValueError, match="core VERSION does not match release"):
        validate_payload(wrong_payload, RELEASE)

    wrong_manifest = _manifest(wrong_payload)
    valid_manifest = _manifest(valid_payload)
    wrong_paths = {item["id"]: wrong_payload / item["url"] for item in wrong_manifest["items"]}
    version, _ = _member(wrong_paths["core"], "VERSION")
    assert version != b"0.2.0\n"
    assert _sizes(wrong_payload) == _sizes(valid_payload)
    _assert_archive_digests_match(wrong_payload, wrong_manifest)
    for item in wrong_manifest["items"]:
        if item["id"] != "core":
            assert item == next(entry for entry in valid_manifest["items"] if entry["id"] == item["id"])
            assert wrong_paths[item["id"]].read_bytes() == (valid_payload / item["url"]).read_bytes()


def test_wrong_size_only_increments_declared_expanded_sizes_by_one(tmp_path: Path) -> None:
    payload = _payload(build_fixture(tmp_path, wrong_size=True))

    validate_payload(payload, RELEASE)

    manifest = _manifest(payload)
    sizes = _sizes(payload)
    expanded_sizes = {
        item["unpack_to"]: validate_entries(payload / item["url"], item["unpack_to"])
        for item in manifest["items"]
    }
    assert sizes == {destination: total + 1 for destination, total in expanded_sizes.items()}
    _assert_archive_digests_match(payload, manifest)
