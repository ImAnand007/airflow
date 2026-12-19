import hashlib
import io
import json
import lzma
import tarfile
from dataclasses import dataclass
from pathlib import Path

import pytest

from tools.packaging.payload import stage_payload, validate_payload
from tools.packaging.payload_entries import MAXIMUM_VERSION_BYTES, validate_entries

RELEASE = "0.2.0"
REGULAR = 0o644
EXECUTABLE = 0o755
CORE_BASE_ENTRIES = [
    ("runtime/server.py", "file", b"server"),
    ("data/models.lock.json", "file", b"{}"),
]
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
    root: Path


def write_archive(path: Path, entries: list[tuple[str, str, bytes | str]]) -> Path:
    with tarfile.open(path, "w:xz", format=tarfile.PAX_FORMAT) as archive:
        for name, kind, body in entries:
            info = tarfile.TarInfo(name)
            if kind in ("dir", "symlink", "hardlink"):
                info.mode = 0o755 if kind == "dir" else 0o777
                info.type = {"dir": tarfile.DIRTYPE, "symlink": tarfile.SYMTYPE,
                             "hardlink": tarfile.LNKTYPE}[kind]
                if kind != "dir":
                    info.linkname = str(body)
                archive.addfile(info)
                continue
            info.mode = EXECUTABLE if kind == "executable" else REGULAR
            content = body if isinstance(body, bytes) else body.encode("utf-8")
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return path


def core_archive(path: Path, version: bytes) -> Path:
    return write_archive(path, [*CORE_BASE_ENTRIES, ("VERSION", "file", version)])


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


def archive_bytes(files: dict[str, tuple[bytes, int]], overrides: dict[str, bytes] | None = None) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:xz") as archive:
        for name, (body, mode) in files.items():
            content = (overrides or {}).get(name, body)
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(content), mode
            archive.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


def archive_record(identifier: str, name: str, body: bytes) -> dict[str, object]:
    return {
        "id": identifier, "kind": "archive", "url": name, "sha256": hashlib.sha256(body).hexdigest(),
        "bytes": len(body), "unpack_to": identifier, "required": True,
        "title": {"es": f"Titulo {identifier}", "en": f"Title {identifier}"},
    }


def replace_core_archive(payload: PayloadFixture, body: bytes) -> None:
    name = REQUIRED_ARCHIVES["core"]
    (payload.source / name).write_bytes(body)
    record = next(record for record in payload.document["items"] if record["id"] == "core")
    record.update(sha256=hashlib.sha256(body).hexdigest(), bytes=len(body))
    (payload.source / "manifest.json").write_text(json.dumps(payload.document))


@pytest.fixture
def payload(tmp_path: Path) -> PayloadFixture:
    source = tmp_path / "source"
    source.mkdir(parents=True)
    records = []
    for identifier, name in REQUIRED_ARCHIVES.items():
        body = archive_bytes(archive_files(identifier))
        (source / name).write_bytes(body)
        records.append(archive_record(identifier, name, body))
    document = {"version": 1, "release": RELEASE, "items": records}
    (source / "manifest.json").write_text(json.dumps(document))
    return PayloadFixture(source, document, tmp_path)


@pytest.mark.parametrize("body", [b"0.2.0", b"0.2.0\n", b"0.2.0\r\n", b"0.2.0\r"])
def test_core_version_accepts_the_release_with_trailing_cr_or_lf_only(tmp_path: Path, body: bytes) -> None:
    path = core_archive(tmp_path / "core.tar.xz", body)

    validate_entries(path, "core", RELEASE)


@pytest.mark.parametrize("body", [
    b"0.1.0\n", b" 0.2.0\n", b"0.2.0 \n", b"\n0.2.0", b"0.2.0\n0.1.0", b"0.2.0\t\n",
])
def test_core_version_mismatch_is_refused(tmp_path: Path, body: bytes) -> None:
    path = core_archive(tmp_path / "core.tar.xz", body)

    with pytest.raises(ValueError, match="does not match release"):
        validate_entries(path, "core", RELEASE)


def test_core_version_validation_remains_optional_without_release(tmp_path: Path) -> None:
    path = core_archive(tmp_path / "core.tar.xz", b"0.1.0\n")

    assert validate_entries(path, "core") == len(b"server") + len(b"{}") + len(b"0.1.0\n")


@pytest.mark.parametrize(("entries", "reason"), [
    ([*CORE_BASE_ENTRIES, ("VERSION", "dir", b"")], "regular file"),
    ([*CORE_BASE_ENTRIES, ("VERSION", "symlink", "VERSION")], "symbolic link"),
    ([*CORE_BASE_ENTRIES, ("VERSION", "hardlink", "VERSION")], "hard link"),
])
def test_core_version_must_be_a_non_link_regular_file(
    tmp_path: Path, entries: list[tuple[str, str, bytes | str]], reason: str
) -> None:
    path = write_archive(tmp_path / "core.tar.xz", entries)

    with pytest.raises(ValueError, match=reason):
        validate_entries(path, "core", RELEASE)


def test_core_version_larger_than_the_limit_is_refused(tmp_path: Path) -> None:
    body = b"0.2.0\n" + b" " * MAXIMUM_VERSION_BYTES
    path = core_archive(tmp_path / "core.tar.xz", body)

    with pytest.raises(ValueError, match="larger than"):
        validate_entries(path, "core", RELEASE)


def test_declared_oversize_core_version_is_refused_before_reading(tmp_path: Path) -> None:
    header = tarfile.TarInfo("VERSION")
    header.size = MAXIMUM_VERSION_BYTES + 1
    path = tmp_path / "core.tar.xz"
    path.write_bytes(lzma.compress(header.tobuf(format=tarfile.USTAR_FORMAT) + b"\0" * 1024))

    with pytest.raises(ValueError, match="larger than"):
        validate_entries(path, "core", RELEASE)


def test_valid_0_2_0_payload_validates_and_stages(payload: PayloadFixture) -> None:
    validate_payload(payload.source, RELEASE)
    destination = payload.root / "staged"

    stage_payload(payload.source, destination, RELEASE)

    assert (destination / REQUIRED_ARCHIVES["core"]).is_file()


def test_validate_payload_refuses_core_version_mismatch(payload: PayloadFixture) -> None:
    replace_core_archive(payload, archive_bytes(archive_files("core"), {"VERSION": b"0.1.0\n"}))

    with pytest.raises(ValueError, match="does not match release"):
        validate_payload(payload.source, RELEASE)


def test_stage_payload_refuses_core_version_mismatch_and_cleans_staging(payload: PayloadFixture) -> None:
    replace_core_archive(payload, archive_bytes(archive_files("core"), {"VERSION": b"0.1.0\n"}))
    destination = payload.root / "staged"

    with pytest.raises(ValueError, match="does not match release"):
        stage_payload(payload.source, destination, RELEASE)

    assert not destination.exists()
    assert sorted(path.name for path in payload.root.iterdir()) == ["source"]
