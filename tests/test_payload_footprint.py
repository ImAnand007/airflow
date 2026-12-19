import hashlib
import io
import json
import plistlib
import sys
import tarfile
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from tools.packaging import build_offline
from tools.packaging.payload import stage_payload, validate_payload
from tools.packaging.payload_entries import validate_entries

RELEASE = "0.2.0"
EXECUTABLE = 0o755
REGULAR = 0o644
PRIVATE = 0o600
SHARED_FILE = 0o644
SHARED_DIRECTORY = 0o755
CHECK_MODES = sys.platform != "win32"


@dataclass
class PayloadFixture:
    source: Path
    document: dict[str, object]
    sizes: dict[str, int]
    root: Path


@dataclass
class FakeStager:
    sizes: dict[str, int] | None = None
    existing_sizes: str | None = None
    calls: list[tuple[Path, Path, str]] = field(default_factory=list)

    def stage(self, source: Path, destination: Path, release: str) -> dict[str, int] | None:
        self.calls.append((source, destination, release))
        destination.mkdir(parents=True)
        (destination / "manifest.json").write_text("{}", encoding="utf-8")
        if self.existing_sizes is not None:
            (destination / "sizes.json").write_text(self.existing_sizes, encoding="utf-8")
        return self.sizes


def archive_files(identifier: str) -> dict[str, tuple[bytes, int]]:
    if identifier == "runtime":
        return {"bin/python3": (b"python", EXECUTABLE)}
    if identifier == "core":
        return {
            "runtime/server.py": (b"server", REGULAR),
            "VERSION": (b"0.2.0\n", REGULAR),
            "data/models.lock.json": (b"{}\n", REGULAR),
        }
    files = {"config.json": (b"config", REGULAR), "model.safetensors": (b"weights", REGULAR)}
    if identifier == "models/stt":
        files["packed.json"] = (b"packed", REGULAR)
    return files


def archive_bytes(files: dict[str, tuple[bytes, int]]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:xz") as archive:
        for name, (body, mode) in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(body), mode
            archive.addfile(info, io.BytesIO(body))
    return buffer.getvalue()


def archive_record(identifier: str, name: str, body: bytes, required: bool) -> dict[str, object]:
    return {
        "id": identifier, "kind": "archive", "url": name, "sha256": hashlib.sha256(body).hexdigest(),
        "bytes": len(body), "unpack_to": identifier, "required": required,
        "title": {"es": f"Titulo {identifier}", "en": f"Title {identifier}"},
    }


def destination_files(identifier: str) -> dict[str, tuple[bytes, int]]:
    return archive_files(identifier) if identifier != "models/whisper" else {"model.bin": (b"optional model", REGULAR)}


@pytest.fixture
def payload(tmp_path: Path) -> PayloadFixture:
    identifiers = [
        ("runtime", True), ("core", True), ("models/selector", True), ("models/prefilter", True),
        ("models/stt", True), ("models/whisper", False),
    ]
    source = tmp_path / "source"
    source.mkdir(parents=True)
    records: list[dict[str, object]] = []
    bodies: dict[str, bytes] = {}
    sizes: dict[str, int] = {}
    for index, (identifier, required) in enumerate(identifiers):
        files = destination_files(identifier)
        body = archive_bytes(files)
        name = f"{identifier.replace('/', '-')}-{index}.tar.xz"
        (source / name).write_bytes(body)
        records.append(archive_record(identifier, name, body, required))
        bodies[name] = body
        sizes[identifier] = sum(len(content) for content, _ in files.values())
    document: dict[str, object] = {"version": 1, "release": RELEASE, "items": records}
    (source / "manifest.json").write_text(json.dumps(document), encoding="utf-8")
    if CHECK_MODES:
        (source / "manifest.json").chmod(PRIVATE)
        for name in bodies:
            (source / name).chmod(PRIVATE)
    return PayloadFixture(source, document, sizes, tmp_path)


def make_app_bundle(root: Path) -> Path:
    bundle = root / "production" / "Freefall.app"
    contents = bundle / "Contents"
    (contents / "Resources").mkdir(parents=True)
    with (contents / "Info.plist").open("wb") as file:
        plistlib.dump({
            "CFBundleIdentifier": "app.freefall.mac",
            "FreefallSetupURL": "https://example.invalid/manifest.json",
        }, file)
    return bundle


def prepare_with_stager(tmp_path: Path, stager: FakeStager) -> Path:
    request = build_offline.OfflineRequest(tmp_path / "payload", RELEASE, tmp_path / "out")
    dependencies = build_offline.OfflineDependencies(
        stage=stager.stage, app_bundle=make_app_bundle(tmp_path),
    )
    return build_offline.prepare_app(request, dependencies, tmp_path / "work")


def test_validate_entries_returns_the_uncompressed_byte_total(tmp_path: Path) -> None:
    files = archive_files("models/stt")
    path = tmp_path / "model.tar.xz"
    path.write_bytes(archive_bytes(files))

    total = validate_entries(path, "models/stt")

    assert total == sum(len(content) for content, _ in files.values())


def test_validate_entries_rejects_an_optional_model_with_only_empty_regular_files(tmp_path: Path) -> None:
    files = {"model.bin": (b"", REGULAR), "README": (b"", REGULAR)}
    path = tmp_path / "optional.tar.xz"
    path.write_bytes(archive_bytes(files))

    with pytest.raises(ValueError, match="zero uncompressed bytes"):
        validate_entries(path, "models/whisper")


def test_validate_entries_preserves_the_empty_required_file_diagnostic(tmp_path: Path) -> None:
    files = archive_files("models/selector")
    files["config.json"] = (b"", REGULAR)
    path = tmp_path / "selector.tar.xz"
    path.write_bytes(archive_bytes(files))

    with pytest.raises(ValueError, match="models/selector archive has an empty config.json"):
        validate_entries(path, "models/selector")


def test_validate_entries_accepts_a_mixed_archive_with_an_empty_extra_file(tmp_path: Path) -> None:
    files = {"model.bin": (b"weights", REGULAR), "README": (b"", REGULAR)}
    path = tmp_path / "mixed.tar.xz"
    path.write_bytes(archive_bytes(files))

    total = validate_entries(path, "models/whisper")

    assert total == len(b"weights")


def test_stage_payload_returns_sizes_for_every_declared_destination(payload: PayloadFixture) -> None:
    destination = payload.root / "staged"

    sizes = stage_payload(payload.source, destination, RELEASE)

    assert sizes == payload.sizes
    assert set(sizes) == {"runtime", "core", "models/selector", "models/prefilter", "models/stt",
                          "models/whisper"}
    assert json.loads((destination / "manifest.json").read_text(encoding="utf-8")) == payload.document


def test_stage_payload_finalizes_shared_modes_without_touching_source(payload: PayloadFixture) -> None:
    destination = payload.root / "staged"
    source_modes = {path.name: path.stat().st_mode & 0o777 for path in payload.source.iterdir()}

    stage_payload(payload.source, destination, RELEASE)

    if not CHECK_MODES:
        return
    assert destination.stat().st_mode & 0o777 == SHARED_DIRECTORY
    for path in destination.iterdir():
        assert path.stat().st_mode & 0o777 == SHARED_FILE
    for name, mode in source_modes.items():
        assert (payload.source / name).stat().st_mode & 0o777 == mode
    assert source_modes["manifest.json"] == PRIVATE


def test_an_extra_required_model_is_refused(payload: PayloadFixture) -> None:
    files = destination_files("models/extra")
    body = archive_bytes(files)
    name = "extra.tar.xz"
    (payload.source / name).write_bytes(body)
    extra = archive_record("models/extra", name, body, True)
    payload.document["items"].append(extra)
    (payload.source / "manifest.json").write_text(json.dumps(payload.document), encoding="utf-8")

    with pytest.raises(ValueError, match="unexpected required archives"):
        validate_payload(payload.source, RELEASE)


def test_an_extra_required_model_is_refused_before_staging(payload: PayloadFixture) -> None:
    files = destination_files("models/extra")
    body = archive_bytes(files)
    name = "extra.tar.xz"
    (payload.source / name).write_bytes(body)
    payload.document["items"].append(archive_record("models/extra", name, body, True))
    (payload.source / "manifest.json").write_text(json.dumps(payload.document), encoding="utf-8")
    destination = payload.root / "staged"

    with pytest.raises(ValueError, match="unexpected required archives"):
        stage_payload(payload.source, destination, RELEASE)

    assert not destination.exists()


def test_prepare_app_writes_compact_exclusive_sizes_beside_the_manifest(tmp_path: Path) -> None:
    sizes = {"runtime": 123, "core": 456, "models/stt": 789}
    stager = FakeStager(sizes=sizes)

    app_copy = prepare_with_stager(tmp_path, stager)

    payload_folder = app_copy / "Contents" / "Resources" / "Payload"
    sizes_path = payload_folder / "sizes.json"
    assert sizes_path.read_text(encoding="utf-8") == '{"core":456,"models/stt":789,"runtime":123}'
    assert (payload_folder / "manifest.json").read_text(encoding="utf-8") == "{}"
    assert stager.calls == [(tmp_path / "payload", payload_folder, RELEASE)]
    if CHECK_MODES:
        assert sizes_path.stat().st_mode & 0o777 == SHARED_FILE


def test_prepare_app_does_not_overwrite_an_existing_sizes_file(tmp_path: Path) -> None:
    stager = FakeStager(sizes={"runtime": 123}, existing_sizes="keep")

    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        prepare_with_stager(tmp_path, stager)

    payload_folder = tmp_path / "work" / "Freefall.app" / "Contents" / "Resources" / "Payload"
    assert (payload_folder / "sizes.json").read_text(encoding="utf-8") == "keep"
    assert (payload_folder / "manifest.json").read_text(encoding="utf-8") == "{}"


def test_prepare_app_skips_sizes_when_a_legacy_stager_returns_none(tmp_path: Path) -> None:
    stager = FakeStager(sizes=None)

    app_copy = prepare_with_stager(tmp_path, stager)

    payload_folder = app_copy / "Contents" / "Resources" / "Payload"
    assert sorted(path.name for path in payload_folder.iterdir()) == ["manifest.json"]
