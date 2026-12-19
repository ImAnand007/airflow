import hashlib
import io
import json
import tarfile
from dataclasses import dataclass
from pathlib import Path

import pytest

from tools.packaging.payload import stage_payload, validate_payload

RELEASE = "0.2.0"
MAXIMUM_MANIFEST_BYTES = 1 << 20
MAXIMUM_INT64 = (1 << 63) - 1
EXECUTABLE = 0o755
REGULAR = 0o644
REQUIRED_ARCHIVES = {
    "runtime": "runtime-0123456789ab-macos-arm64.tar.xz",
    "core": "core-0.2.0.tar.xz",
    "models/selector": "selector-aaaaaaaa.tar.xz",
    "models/prefilter": "prefilter-bbbbbbbb.tar.xz",
    "models/stt": "stt-cccccccc.tar.xz",
}


@dataclass
class PayloadFixture:
    source: Path
    document: dict[str, object]
    bodies: dict[str, bytes]
    root: Path


def digest(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def archive_files(identifier: str, without: str = "") -> dict[str, tuple[bytes, int]]:
    if identifier == "runtime":
        files = {"bin/python3": (b"python", EXECUTABLE)}
    elif identifier == "core":
        files = {"runtime/server.py": (b"server", REGULAR), "VERSION": (b"0.2.0\n", REGULAR),
                 "data/models.lock.json": (b"{}\n", REGULAR)}
    else:
        files = {"config.json": (b"config", REGULAR), "model.safetensors": (b"weights", REGULAR)}
        files.update({"packed.json": (b"packed", REGULAR)} if identifier == "models/stt" else {})
    files.pop(without, None)
    return files


def archive_bytes(files: dict[str, tuple[bytes, int]]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:xz") as archive:
        for name, (body, mode) in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(body), mode
            archive.addfile(info, io.BytesIO(body))
    return buffer.getvalue()


def archive_record(identifier: str, name: str, body: bytes, required: bool = True) -> dict[str, object]:
    title = {"es": f"Titulo {identifier}", "en": f"Title {identifier}"}
    return {"id": identifier, "kind": "archive", "url": name, "sha256": digest(body), "bytes": len(body),
            "unpack_to": identifier, "required": required, "title": title}


def rewrite_manifest(source: Path, document: dict[str, object]) -> None:
    (source / "manifest.json").write_text(json.dumps(document))


def record_for(document: dict[str, object], identifier: str) -> dict[str, object]:
    return next(record for record in document["items"] if record["id"] == identifier)


def replace_archive(payload: PayloadFixture, identifier: str, body: bytes) -> None:
    name = REQUIRED_ARCHIVES[identifier]
    (payload.source / name).write_bytes(body)
    record = record_for(payload.document, identifier)
    record.update(sha256=digest(body), bytes=len(body))
    payload.bodies[name] = body
    rewrite_manifest(payload.source, payload.document)


def assert_invalid(source: Path) -> None:
    with pytest.raises(ValueError):
        validate_payload(source, RELEASE)


def reject_document(payload: PayloadFixture) -> None:
    rewrite_manifest(payload.source, payload.document)
    assert_invalid(payload.source)


@pytest.fixture
def payload(tmp_path: Path) -> PayloadFixture:
    bodies = {name: archive_bytes(archive_files(identifier)) for identifier, name in REQUIRED_ARCHIVES.items()}
    records = [archive_record(identifier, name, bodies[name]) for identifier, name in REQUIRED_ARCHIVES.items()]
    document = {"version": 1, "release": RELEASE, "items": records}
    source = tmp_path / "source"
    source.mkdir(parents=True)
    (source / "manifest.json").write_text(json.dumps(document))
    for name, body in bodies.items():
        (source / name).write_bytes(body)
    return PayloadFixture(source, document, bodies, tmp_path)


def test_a_complete_payload_validates_without_writing_to_source(payload: PayloadFixture) -> None:
    before = sorted(path.name for path in payload.source.iterdir())
    validate_payload(payload.source, RELEASE)
    assert sorted(path.name for path in payload.source.iterdir()) == before


def test_staging_copies_only_manifest_and_declared_archives(payload: PayloadFixture) -> None:
    optional_name = "whisper-12345678.tar.xz"
    optional_body = archive_bytes({"model.bin": (b"optional model", REGULAR)})
    (payload.source / optional_name).write_bytes(optional_body)
    payload.document["items"].append(archive_record("models/whisper", optional_name, optional_body, False))
    rewrite_manifest(payload.source, payload.document)
    (payload.source / "unrelated.txt").write_text("must not be copied")
    destination = payload.root / "staged"
    stage_payload(payload.source, destination, RELEASE)
    expected_names = sorted(["manifest.json", *payload.bodies, optional_name])
    assert sorted(path.name for path in destination.iterdir()) == expected_names
    assert (destination / "manifest.json").read_bytes() == (payload.source / "manifest.json").read_bytes()
    for name, body in {**payload.bodies, optional_name: optional_body}.items():
        assert (destination / name).read_bytes() == body


def test_the_manifest_must_be_exactly_lowercase(payload: PayloadFixture) -> None:
    manifest = payload.source / "manifest.json"
    body = manifest.read_bytes()
    manifest.unlink()
    (payload.source / "Manifest.json").write_bytes(body)
    assert_invalid(payload.source)


@pytest.mark.parametrize(("field", "replacement"), [
    ("version", 2), ("version", 0), ("version", True), ("version", "1"), ("version", 1.0),
    ("release", "0.3.0"), ("release", 2), ("release", None), ("release", True),
])
def test_manifest_version_and_release_must_be_valid(payload: PayloadFixture, field: str, replacement: object) -> None:
    payload.document[field] = replacement
    reject_document(payload)


@pytest.mark.parametrize("identifier", sorted(REQUIRED_ARCHIVES))
def test_every_required_archive_must_be_present(payload: PayloadFixture, identifier: str) -> None:
    payload.document["items"] = [record for record in payload.document["items"] if record["id"] != identifier]
    reject_document(payload)


@pytest.mark.parametrize("identifier", sorted(REQUIRED_ARCHIVES))
def test_required_archives_must_be_marked_required(payload: PayloadFixture, identifier: str) -> None:
    record_for(payload.document, identifier)["required"] = False
    reject_document(payload)


def test_destinations_and_identifiers_are_restricted(payload: PayloadFixture) -> None:
    record_for(payload.document, "models/stt")["unpack_to"] = "models/other"
    reject_document(payload)
    record_for(payload.document, "models/stt")["unpack_to"] = "models/stt"
    for destination in ("apps", "runtime-extra", "models/", "models/a/b", "models/../escape", "models/.hidden",
                        "/models/x"):
        payload.document["items"].append(archive_record(destination, "extra.tar.xz", b"extra", False))
        reject_document(payload)
        payload.document["items"].pop()


def test_duplicate_identifiers_names_and_paths_are_rejected_case_insensitively(payload: PayloadFixture) -> None:
    payload.document["items"].append(archive_record("models/Foo", "first.tar.xz", b"x", False))
    payload.document["items"].append(archive_record("models/foo", "second.tar.xz", b"x", False))
    reject_document(payload)
    payload.document["items"] = payload.document["items"][:-2]
    payload.document["items"].append(archive_record("models/one", "Same.tar.xz", b"x", False))
    payload.document["items"].append(archive_record("models/two", "same.tar.xz", b"x", False))
    reject_document(payload)


@pytest.mark.parametrize(("target_size", "should_pass"), [
    (MAXIMUM_MANIFEST_BYTES + 1, False), (MAXIMUM_MANIFEST_BYTES, True),
])
def test_manifest_size_limit_is_enforced(payload: PayloadFixture, target_size: int, should_pass: bool) -> None:
    manifest = payload.source / "manifest.json"
    body = manifest.read_bytes()
    manifest.write_bytes(body + b" " * (target_size - len(body)))
    if should_pass:
        validate_payload(payload.source, RELEASE)
    else:
        assert_invalid(payload.source)


@pytest.mark.parametrize(("field", "replacement"), [
    ("url", "archive name.tar.xz"), ("kind", "file"), ("required", 1), ("sha256", None), ("url", "archive.tar.gz"),
    ("url", "archive\\name.tar.xz"), ("bytes", 0), ("url", "ñandu.tar.xz"), ("kind", "Archive"), ("sha256", "g" * 64),
    ("title", {"es": "", "en": "The engine"}), ("bytes", -1), ("bytes", MAXIMUM_INT64 + 1), ("url", 12), ("kind", None),
    ("title", {"es": "El motor", "en": "The engine", "fr": "Le moteur"}), ("title", {"es": "El motor"}), ("kind", 1),
    ("sha256", 123), ("title", {"es": "  ", "en": "The engine"}), ("url", "folder/archive.tar.xz"), ("title", "title"),
    ("url", "archive.tar.xz.txt"), ("sha256", "A" * 63 + "z"), ("url", ".tar.xz"), ("required", "true"),
    ("url", "https://example.com/archive.tar.xz"), ("bytes", "12"), ("url", "archive.TAR.XZ"), ("sha256", "a" * 63),
    ("sha256", "a" * 65), ("url", "archive.tar.xz\n"), ("bytes", 12.0), ("bytes", True),
])
def test_archive_fields_and_titles_are_rejected(payload: PayloadFixture, field: str, replacement: object) -> None:
    record_for(payload.document, "runtime")[field] = replacement
    reject_document(payload)


def test_manifest_structure_requires_exact_fields(payload: PayloadFixture) -> None:
    entries = payload.document["items"]
    payload.document["items"] = {"runtime": "archive"}
    reject_document(payload)
    payload.document["items"] = entries
    record = record_for(payload.document, "runtime")
    del record["title"]
    record["extra"] = "field"
    reject_document(payload)


def test_total_archive_bytes_must_fit_int64(payload: PayloadFixture) -> None:
    half = MAXIMUM_INT64 // 2 + 1
    record_for(payload.document, "runtime")["bytes"] = half
    record_for(payload.document, "core")["bytes"] = half
    reject_document(payload)


def test_symbolic_links_are_rejected(payload: PayloadFixture) -> None:
    root_link = payload.root / "linked-source"
    root_link.symlink_to(payload.source, target_is_directory=True)
    assert_invalid(root_link)
    manifest, real_manifest = payload.source / "manifest.json", payload.root / "real-manifest.json"
    manifest.rename(real_manifest)
    manifest.symlink_to(real_manifest)
    assert_invalid(payload.source)
    manifest.unlink()
    real_manifest.rename(manifest)
    name = REQUIRED_ARCHIVES["runtime"]
    real_archive = payload.root / "real-archive.tar.xz"
    (payload.source / name).rename(real_archive)
    (payload.source / name).symlink_to(real_archive)
    assert_invalid(payload.source)


def test_manifest_and_archive_files_must_be_regular_and_match_manifest(payload: PayloadFixture) -> None:
    manifest = payload.source / "manifest.json"
    manifest.unlink()
    manifest.mkdir()
    assert_invalid(payload.source)
    manifest.rmdir()
    rewrite_manifest(payload.source, payload.document)
    name = REQUIRED_ARCHIVES["runtime"]
    runtime = payload.source / name
    runtime.unlink()
    runtime.mkdir()
    assert_invalid(payload.source)
    runtime.rmdir()
    runtime.write_bytes(payload.bodies[name])
    core = payload.source / REQUIRED_ARCHIVES["core"]
    core.unlink()
    assert_invalid(payload.source)
    core.write_bytes(payload.bodies[REQUIRED_ARCHIVES["core"]])
    runtime.write_bytes(runtime.read_bytes() + b"more")
    assert_invalid(payload.source)
    body = bytearray(payload.bodies[name])
    body[0] ^= 1
    runtime.write_bytes(bytes(body))
    assert_invalid(payload.source)


def test_stage_rejects_a_bad_digest_and_cleans_temporary_files(payload: PayloadFixture) -> None:
    path = payload.source / REQUIRED_ARCHIVES["models/stt"]
    body = bytearray(path.read_bytes())
    body[0] ^= 1
    path.write_bytes(bytes(body))
    destination = payload.root / "staged"
    with pytest.raises(ValueError):
        stage_payload(payload.source, destination, RELEASE)
    assert not destination.exists()
    assert sorted(path.name for path in payload.root.iterdir()) == ["source"]


def test_valid_digest_with_invalid_content_is_rejected_without_staging_leftovers(payload: PayloadFixture) -> None:
    replace_archive(payload, "core", archive_bytes(archive_files("core", without="VERSION")))
    assert_invalid(payload.source)
    replace_archive(payload, "runtime", archive_bytes({"bin/python3": (b"python", REGULAR)}))
    assert_invalid(payload.source)
    destination = payload.root / "staged"
    with pytest.raises(ValueError):
        stage_payload(payload.source, destination, RELEASE)
    assert not destination.exists()
    assert sorted(path.name for path in payload.root.iterdir()) == ["source"]


def test_stage_requires_a_fresh_destination(payload: PayloadFixture) -> None:
    destination = payload.root / "staged"
    destination.mkdir()
    marker = destination / "keep.txt"
    marker.write_text("keep")
    with pytest.raises(ValueError):
        stage_payload(payload.source, destination, RELEASE)
    assert marker.read_text() == "keep"
    assert sorted(path.name for path in payload.root.iterdir()) == ["source", "staged"]
