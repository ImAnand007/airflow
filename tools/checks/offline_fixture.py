from __future__ import annotations

import hashlib
import io
import json
import plistlib
import tarfile
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

RELEASE = "0.2.0"
APP_NAME = "Freefall.app"
PAYLOAD_PATH = Path("Contents", "Resources", "Payload")
CORE_VERSION = b"0.2.0\n"
MISMATCHED_CORE_VERSION = b"0.1.0\n"
EXECUTABLE_MODE = 0o755
REGULAR_MODE = 0o644


@dataclass(frozen=True)
class _ArchiveMember:
    name: str
    contents: bytes
    mode: int = REGULAR_MODE


@dataclass(frozen=True)
class _ArchivePlan:
    identifier: str
    archive_name: str
    title_spanish: str
    title_english: str
    members: tuple[_ArchiveMember, ...]


class _ManifestItem(TypedDict):
    id: str
    kind: str
    url: str
    sha256: str
    bytes: int
    unpack_to: str
    required: bool
    title: dict[str, str]


class _ManifestDocument(TypedDict):
    version: int
    release: str
    items: list[_ManifestItem]


def _archive_plans(wrong_version: bool) -> tuple[_ArchivePlan, ...]:
    core_version = MISMATCHED_CORE_VERSION if wrong_version else CORE_VERSION

    return (
        _ArchivePlan(
            "runtime",
            f"runtime-{RELEASE}.tar.xz",
            "El motor",
            "The engine",
            (_ArchiveMember("bin/python3", b"synthetic interpreter\n", EXECUTABLE_MODE),),
        ),
        _ArchivePlan(
            "core",
            f"core-{RELEASE}.tar.xz",
            "El núcleo",
            "The core",
            (
                _ArchiveMember("runtime/server.py", b"synthetic server\n"),
                _ArchiveMember("VERSION", core_version),
                _ArchiveMember("data/models.lock.json", b'{"models":{}}\n'),
            ),
        ),
        _ArchivePlan(
            "models/selector",
            "selector.tar.xz",
            "El selector",
            "The selector",
            (
                _ArchiveMember("config.json", b'{"model":"selector"}\n'),
                _ArchiveMember("model.safetensors", b"synthetic selector weights\n"),
            ),
        ),
        _ArchivePlan(
            "models/prefilter",
            "prefilter.tar.xz",
            "El prefiltro",
            "The prefilter",
            (
                _ArchiveMember("config.json", b'{"model":"prefilter"}\n'),
                _ArchiveMember("model.safetensors", b"synthetic prefilter weights\n"),
            ),
        ),
        _ArchivePlan(
            "models/stt",
            "stt.tar.xz",
            "El oído (Parakeet)",
            "The ear (Parakeet)",
            (
                _ArchiveMember("config.json", b'{"model":"stt"}\n'),
                _ArchiveMember("model.safetensors", b"synthetic stt weights\n"),
                _ArchiveMember("packed.json", b'{"bits":8}\n'),
            ),
        ),
    )


def _write_archive(path: Path, members: tuple[_ArchiveMember, ...]) -> None:
    with tarfile.open(path, "w:xz", format=tarfile.PAX_FORMAT) as archive:
        for member in members:
            info = tarfile.TarInfo(member.name)
            info.mode = member.mode
            info.mtime = 0
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.size = len(member.contents)
            archive.addfile(info, io.BytesIO(member.contents))


def _manifest_item(plan: _ArchivePlan, digest: str, compressed_bytes: int) -> _ManifestItem:
    return {
        "id": plan.identifier,
        "kind": "archive",
        "url": plan.archive_name,
        "sha256": digest,
        "bytes": compressed_bytes,
        "unpack_to": plan.identifier,
        "required": True,
        "title": {"es": plan.title_spanish, "en": plan.title_english},
    }


def _write_manifest(path: Path, items: list[_ManifestItem]) -> None:
    document: _ManifestDocument = {"version": 1, "release": RELEASE, "items": items}
    with path.open("w", encoding="utf-8") as file:
        json.dump(document, file, indent=1)
        file.write("\n")


def _write_payload(payload: Path, plans: tuple[_ArchivePlan, ...]) -> dict[str, int]:
    items: list[_ManifestItem] = []
    expanded_sizes: dict[str, int] = {}
    for plan in plans:
        archive_path = payload / plan.archive_name
        _write_archive(archive_path, plan.members)
        archive_bytes = archive_path.read_bytes()
        expanded_sizes[plan.identifier] = sum(len(member.contents) for member in plan.members)
        items.append(_manifest_item(plan, hashlib.sha256(archive_bytes).hexdigest(), len(archive_bytes)))

    _write_manifest(payload / "manifest.json", items)
    return expanded_sizes


def _write_sizes(path: Path, expanded_sizes: dict[str, int], wrong_size: bool) -> None:
    increment = 1 if wrong_size else 0
    declared_sizes = {
        destination: size + increment
        for destination, size in expanded_sizes.items()
    }
    contents = json.dumps(declared_sizes, separators=(",", ":"), sort_keys=True)
    path.write_text(contents, encoding="utf-8")


def _write_info_plist(path: Path) -> None:
    info = {
        "CFBundleName": "Freefall",
        "CFBundleDisplayName": "Freefall",
        "CFBundleIdentifier": "app.freefall.mac",
        "CFBundleExecutable": "freefall",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": RELEASE,
        "CFBundleVersion": RELEASE,
        "LSMinimumSystemVersion": "14.0",
        "LSUIElement": True,
        "NSHighResolutionCapable": True,
        "FreefallBundledPayload": True,
    }
    with path.open("wb") as file:
        plistlib.dump(info, file)


def build_fixture(folder: Path, *, wrong_version: bool = False, wrong_size: bool = False) -> Path:
    """Build a tiny synthetic offline Freefall.app inside an existing folder.

    Args:
        folder: Existing empty temporary folder that will hold Freefall.app.
        wrong_version: Make core/VERSION disagree with the release.
        wrong_size: Declare each archive's expanded size one byte too large.

    Returns:
        Path of the newly created Freefall.app directory.
    """
    application = folder / APP_NAME
    payload = application / PAYLOAD_PATH
    payload.mkdir(parents=True, exist_ok=False)

    _write_info_plist(application / "Contents" / "Info.plist")
    expanded_sizes = _write_payload(payload, _archive_plans(wrong_version))
    _write_sizes(payload / "sizes.json", expanded_sizes, wrong_size)

    return application
