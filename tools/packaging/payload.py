from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from tools.packaging.payload_entries import validate_entries

MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
MAXIMUM_MANIFEST_BYTES = 1 << 20
MAXIMUM_INT64 = (1 << 63) - 1
STREAM_BLOCK_BYTES = 1 << 20
ARCHIVE_KIND = "archive"
MODEL_DESTINATION_PREFIX = "models/"
REQUIRED_DESTINATIONS = frozenset({"runtime", "core", "models/selector", "models/prefilter", "models/stt"})
STAGED_DIRECTORY_MODE, STAGED_FILE_MODE = 0o755, 0o644
DOCUMENT_KEYS = frozenset({"version", "release", "items"})
ARCHIVE_KEYS = frozenset({"id", "kind", "url", "sha256", "bytes", "unpack_to", "required", "title"})
TITLE_LANGUAGES = ("es", "en")
ARCHIVE_NAME_PATTERN = re.compile(r"[A-Za-z0-9._+-]+\.tar\.xz")
SLUG_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*")
SHA256_PATTERN = re.compile(r"[0-9a-fA-F]{64}")


@dataclass(frozen=True)
class Archive:
    identifier: str
    archive_name: str
    sha256: str
    declared_bytes: int
    destination: str
    is_required: bool


def validate_payload(source: Path, release: str) -> None:
    """Validate the manifest and declared archives without writing to disk."""
    raw_manifest = _read_manifest(source)
    archives = _validate_manifest(raw_manifest, release)
    for archive in archives:
        archive_path = _verify_archive(source, archive)
        validate_entries(archive_path, archive.destination, release)


def stage_payload(source: Path, destination: Path, release: str) -> dict[str, int]:
    """Copy manifest.json and declared archives into a fresh destination and return bytes by destination."""
    raw_manifest = _read_manifest(source)
    archives = _validate_manifest(raw_manifest, release)
    _ensure_fresh_destination(destination)
    staging_directory = _make_staging_directory(destination)
    sizes: dict[str, int] = {}
    try:
        (staging_directory / MANIFEST_NAME).write_bytes(raw_manifest)
        for archive in archives:
            _copy_archive(source, staging_directory, archive)
            sizes[archive.destination] = validate_entries(
                staging_directory / archive.archive_name, archive.destination, release)
        _ensure_fresh_destination(destination)
        _finalize_staging_permissions(staging_directory, archives)
        os.rename(staging_directory, destination)
    except Exception:
        shutil.rmtree(staging_directory)
        raise
    return sizes


def _read_manifest(source: Path) -> bytes:
    try:
        source_status = os.lstat(source)
    except OSError as error:
        raise ValueError("payload source does not exist") from error
    if not stat.S_ISDIR(source_status.st_mode):
        raise ValueError("payload source must be a real directory")

    try:
        names = os.listdir(source)
    except OSError as error:
        raise ValueError("cannot read payload directory") from error
    if MANIFEST_NAME not in names:
        raise ValueError("payload must contain lowercase manifest.json at its root")

    manifest_path = source / MANIFEST_NAME
    try:
        manifest_status = os.lstat(manifest_path)
    except OSError as error:
        raise ValueError("manifest.json is missing or unreadable") from error
    if not stat.S_ISREG(manifest_status.st_mode):
        raise ValueError("manifest.json must be a regular file")
    if manifest_status.st_size > MAXIMUM_MANIFEST_BYTES:
        raise ValueError("manifest.json is larger than 1 MiB")

    try:
        with open(manifest_path, "rb") as file:
            raw_manifest = file.read(MAXIMUM_MANIFEST_BYTES + 1)
    except OSError as error:
        raise ValueError("cannot read manifest.json") from error
    if len(raw_manifest) > MAXIMUM_MANIFEST_BYTES:
        raise ValueError("manifest.json is larger than 1 MiB")
    return raw_manifest


def _validate_manifest(raw_manifest: bytes, release: str) -> tuple[Archive, ...]:
    document = _decode_manifest(raw_manifest)
    if set(document) != DOCUMENT_KEYS:
        raise ValueError("manifest must contain exactly version, release and items")
    version = document["version"]
    if isinstance(version, bool) or not isinstance(version, int) or version != MANIFEST_VERSION:
        raise ValueError("manifest version must be 1")
    declared_release = document["release"]
    if not isinstance(declared_release, str) or declared_release != release:
        raise ValueError(f"manifest release {declared_release!r} does not match {release!r}")
    entries = document["items"]
    if not isinstance(entries, list):
        raise ValueError("manifest items must be a list")

    archives = tuple(_parse_archive(entry, index) for index, entry in enumerate(entries))
    _validate_archive_collection(archives)
    return archives


def _decode_manifest(raw_manifest: bytes) -> dict[str, object]:
    try:
        parsed: object = json.loads(raw_manifest.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("manifest.json is not valid JSON") from error
    if not isinstance(parsed, dict):
        raise ValueError("manifest root must be an object")
    return parsed


def _parse_archive(entry: object, index: int) -> Archive:
    prefix = f"items[{index}]"
    if not isinstance(entry, dict):
        raise ValueError(f"{prefix} must be an object")
    if set(entry) != ARCHIVE_KEYS:
        raise ValueError(f"{prefix} must contain exactly the archive fields")

    kind = entry["kind"]
    identifier = entry["id"]
    destination = entry["unpack_to"]
    archive_name = entry["url"]
    checksum = entry["sha256"]
    declared_bytes = entry["bytes"]
    is_required = entry["required"]

    if kind != ARCHIVE_KIND:
        raise ValueError(f"{prefix}.kind must be {ARCHIVE_KIND}")
    if not isinstance(identifier, str) or not isinstance(destination, str):
        raise ValueError(f"{prefix}.id and unpack_to must be strings")
    if not isinstance(archive_name, str):
        raise ValueError(f"{prefix}.url must be a string")
    if not isinstance(checksum, str):
        raise ValueError(f"{prefix}.sha256 must be a string")
    if isinstance(declared_bytes, bool) or not isinstance(declared_bytes, int):
        raise ValueError(f"{prefix}.bytes must be an integer")
    if not isinstance(is_required, bool):
        raise ValueError(f"{prefix}.required must be a boolean")
    if identifier != destination:
        raise ValueError(f"{prefix}.id must equal unpack_to")
    if not _is_supported_destination(destination):
        raise ValueError(f"{prefix}.unpack_to is not supported: {destination}")
    if destination in REQUIRED_DESTINATIONS and not is_required:
        raise ValueError(f"{prefix} must be required")
    if ARCHIVE_NAME_PATTERN.fullmatch(archive_name) is None:
        raise ValueError(f"{prefix}.url must be a flat local .tar.xz archive name")
    if SHA256_PATTERN.fullmatch(checksum) is None:
        raise ValueError(f"{prefix}.sha256 must be 64 hexadecimal characters")
    if not 0 < declared_bytes <= MAXIMUM_INT64:
        raise ValueError(f"{prefix}.bytes must be a positive Int64")
    _validate_title(entry["title"], f"{prefix}.title")
    return Archive(identifier, archive_name, checksum.lower(), declared_bytes, destination, is_required)


def _is_supported_destination(destination: str) -> bool:
    if destination in REQUIRED_DESTINATIONS:
        return True
    if not destination.startswith(MODEL_DESTINATION_PREFIX):
        return False
    return SLUG_PATTERN.fullmatch(destination[len(MODEL_DESTINATION_PREFIX):]) is not None


def _validate_title(raw: object, field: str) -> None:
    if not isinstance(raw, dict) or set(raw) != {"es", "en"}:
        raise ValueError(f"{field} must contain exactly es and en titles")
    for language in TITLE_LANGUAGES:
        text = raw[language]
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{field}.{language} must be a non-empty string")


def _validate_archive_collection(archives: tuple[Archive, ...]) -> None:
    identifiers: set[str] = set()
    archive_names: set[str] = set()
    destinations: set[str] = set()
    for archive in archives:
        _remember_unique(identifiers, archive.identifier, "id")
        _remember_unique(archive_names, archive.archive_name, "archive name")
        _remember_unique(destinations, archive.destination, "destination")
    present = {archive.destination for archive in archives if archive.is_required}
    if present != REQUIRED_DESTINATIONS:
        raise ValueError(
            f"missing required archives: {sorted(REQUIRED_DESTINATIONS - present)}, "
            f"unexpected required archives: {sorted(present - REQUIRED_DESTINATIONS)}")
    if sum(archive.declared_bytes for archive in archives) > MAXIMUM_INT64:
        raise ValueError("manifest archive bytes exceed Int64")


def _remember_unique(seen: set[str], word: str, description: str) -> None:
    key = word.casefold()
    if key in seen:
        raise ValueError(f"duplicate {description}: {word}")
    seen.add(key)


def _source_archive(source: Path, archive: Archive) -> Path:
    path = source / archive.archive_name
    try:
        status = os.lstat(path)
    except OSError as error:
        raise ValueError(f"archive {archive.archive_name} is missing or unreadable") from error
    if not stat.S_ISREG(status.st_mode):
        raise ValueError(f"archive {archive.archive_name} must be a regular file")
    if status.st_size != archive.declared_bytes:
        raise ValueError(f"archive {archive.archive_name} size does not match manifest")
    return path


def _verify_archive(source: Path, archive: Archive) -> Path:
    path = _source_archive(source, archive)
    hasher = hashlib.sha256()
    read_bytes = 0
    try:
        with open(path, "rb") as file:
            for block in iter(lambda: file.read(STREAM_BLOCK_BYTES), b""):
                hasher.update(block)
                read_bytes += len(block)
    except OSError as error:
        raise ValueError(f"cannot read archive {archive.archive_name}") from error
    if read_bytes != archive.declared_bytes:
        raise ValueError(f"archive {archive.archive_name} size does not match manifest")
    if hasher.hexdigest() != archive.sha256:
        raise ValueError(f"archive {archive.archive_name} digest does not match manifest")
    return path


def _copy_archive(source: Path, staging_directory: Path, archive: Archive) -> None:
    source_path = _source_archive(source, archive)
    target_path = staging_directory / archive.archive_name
    try:
        with open(source_path, "rb") as reader, open(target_path, "xb") as writer:
            copied_bytes, digest = _copy_with_digest(reader, writer, archive)
    except OSError as error:
        raise ValueError(f"cannot stage archive {archive.archive_name}") from error
    if copied_bytes != archive.declared_bytes:
        raise ValueError(f"archive {archive.archive_name} size does not match manifest")
    if digest != archive.sha256:
        raise ValueError(f"archive {archive.archive_name} digest does not match manifest")


def _copy_with_digest(reader: BinaryIO, writer: BinaryIO, archive: Archive) -> tuple[int, str]:
    hasher = hashlib.sha256()
    copied_bytes = 0
    for block in iter(lambda: reader.read(STREAM_BLOCK_BYTES), b""):
        copied_bytes += len(block)
        if copied_bytes > archive.declared_bytes:
            raise ValueError(f"archive {archive.archive_name} grew while copying")
        hasher.update(block)
        writer.write(block)
    return copied_bytes, hasher.hexdigest()


def _ensure_fresh_destination(destination: Path) -> None:
    try:
        os.lstat(destination)
    except FileNotFoundError:
        return
    except OSError as error:
        raise ValueError(f"cannot inspect destination {destination}") from error
    raise ValueError(f"destination already exists: {destination}")


def _make_staging_directory(destination: Path) -> Path:
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix=f".{destination.name}.", dir=destination.parent))
    except OSError as error:
        raise ValueError("cannot create staging directory") from error


def _finalize_staging_permissions(staging_directory: Path, archives: tuple[Archive, ...]) -> None:
    for name in (MANIFEST_NAME, *(archive.archive_name for archive in archives)):
        os.chmod(staging_directory / name, STAGED_FILE_MODE)
    os.chmod(staging_directory, STAGED_DIRECTORY_MODE)
