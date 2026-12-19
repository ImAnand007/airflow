from __future__ import annotations

import argparse
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from tools.packaging.archives import digest_and_size
from tools.packaging.integrity import MAXIMUM_SIZE, SHA256, is_regular_file, is_relative_path
from tools.packaging.release import ROOT
from tools.packaging.runtime_archive import normalized_entry_name

GH = "gh"
ARCHIVE_SUFFIX = ".tar.xz"
DOWNLOAD_BASE = "https://github.com"
RELEASE_FILE = os.path.join(ROOT, "data", "models.release.json")
TAG_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
REPOSITORY_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*\Z")


class InstallError(RuntimeError):
    pass


@dataclass(frozen=True)
class ModelPack:
    identifier: str
    archive_name: str
    sha256: str
    bytes_count: int
    unpack_to: str


def _is_release_url(url: object, tag: str, archive_name: str) -> bool:
    if not isinstance(url, str):
        return False
    prefix = f"{DOWNLOAD_BASE}/"
    suffix = f"/releases/download/{tag}/{archive_name}"
    if not url.startswith(prefix) or not url.endswith(suffix):
        return False

    return REPOSITORY_PATTERN.fullmatch(url[len(prefix):len(url) - len(suffix)]) is not None


def parse_pack(item: object, tag: str) -> ModelPack:
    """Validate one item of the model release index and turn it into a model pack."""
    if not isinstance(item, Mapping):
        raise ValueError("is not an object")
    if item.get("kind") != "archive" or type(item.get("required")) is not bool:
        raise ValueError("must be a required archive")
    title = item.get("title")
    if not (isinstance(title, Mapping) and all(
            isinstance(title.get(language), str) and bool(title[language].strip()) for language in ("en", "es"))):
        raise ValueError("must have an English and Spanish title")

    unpack_to = item.get("unpack_to")
    if not isinstance(unpack_to, str) or not is_relative_path(unpack_to) or not unpack_to.startswith("models/"):
        raise ValueError("must unpack to a safe path under models/")
    if item.get("id") != unpack_to:
        raise ValueError("must have matching id and unpack_to")

    sha256 = item.get("sha256")
    size = item.get("bytes")
    if not isinstance(sha256, str) or SHA256.fullmatch(sha256) is None or sha256 != sha256.lower():
        raise ValueError("must have a lowercase sha256")
    if type(size) is not int or not 0 < size <= MAXIMUM_SIZE:
        raise ValueError("must have a positive byte count")

    slug = unpack_to.rsplit("/", 1)[-1]
    archive_name = f"{slug}-{sha256[:8]}{ARCHIVE_SUFFIX}"
    if not _is_release_url(item.get("url"), tag, archive_name):
        raise ValueError("must have the matching GitHub release archive url")

    return ModelPack(unpack_to, archive_name, sha256, size, unpack_to)


def load_index(path: str) -> tuple[str, list[ModelPack]]:
    """Read and validate a model release index written by publish_models.py."""
    if not is_regular_file(path):
        raise InstallError(f"the model release index is missing or unreadable: {path}")
    try:
        with open(path, encoding="utf-8") as file:
            document = json.load(file)
    except (OSError, ValueError) as error:
        raise InstallError(f"the model release index {path} cannot be read: {error}") from error

    tag = document.get("tag") if isinstance(document, Mapping) else None
    if not isinstance(tag, str) or TAG_PATTERN.fullmatch(tag) is None:
        raise InstallError(f"the model release index {path} is not an object with a valid release tag")
    items = document.get("items")
    if not isinstance(items, list) or not items:
        raise InstallError(f"the model release index {path} lists no items")

    packs: list[ModelPack] = []
    problems: list[str] = []
    for index, item in enumerate(items):
        try:
            packs.append(parse_pack(item, tag))
        except ValueError as error:
            problems.append(f"items[{index}] {error}")
    if problems:
        raise InstallError(f"the model release index {path} is invalid: " + "; ".join(problems))

    _check_unique_packs(packs)

    return tag, packs


def _check_unique_packs(packs: Sequence[ModelPack]) -> None:
    identifiers = [pack.identifier for pack in packs]
    if len(identifiers) != len(set(identifiers)):
        raise InstallError("the model release index lists a duplicate id")
    destinations = [pack.unpack_to.lower() for pack in packs]
    if any(left == right or left.startswith(right + "/") or right.startswith(left + "/")
           for index, left in enumerate(destinations) for right in destinations[index + 1:]):
        raise InstallError("the model release index has overlapping destinations")


def _model_path(root: str, unpack_to: str) -> str:
    current = root
    for component in unpack_to.split("/"):
        current = os.path.join(current, component)
        if os.path.islink(current) or (os.path.lexists(current) and not os.path.isdir(current)):
            raise InstallError(f"the destination {current} is a symbolic link or not a directory")

    return current


def missing_packs(packs: Sequence[ModelPack], root: str) -> list[ModelPack]:
    """The packs whose local folder is absent or empty."""
    missing: list[ModelPack] = []
    for pack in packs:
        path = _model_path(root, pack.unpack_to)
        if not os.path.lexists(path) or not os.listdir(path):
            missing.append(pack)

    return missing


def _verify_archive(pack: ModelPack, path: str) -> None:
    try:
        checksum, size = digest_and_size(path)
    except OSError as error:
        raise InstallError(f"the archive {path} cannot be read: {error}") from error
    if size != pack.bytes_count:
        raise InstallError(f"the archive {pack.archive_name} for {pack.identifier} is {size} bytes, "
                           f"expected {pack.bytes_count}")
    if checksum != pack.sha256:
        raise InstallError(f"the archive {pack.archive_name} for {pack.identifier} has sha256 {checksum}, "
                           f"expected {pack.sha256}")


def _checked_name(member: tarfile.TarInfo, seen: set[str], archive_name: str) -> str:
    name = normalized_entry_name(member)
    if name is None:
        raise InstallError(f"the archive {archive_name} has an unsafe entry name {member.name!r}")
    if not (member.isreg() or member.isdir()):
        raise InstallError(f"the archive {archive_name} has an unsupported entry type for {name!r}")
    if name in seen:
        raise InstallError(f"the archive {archive_name} repeats entry {name!r}")

    seen.add(name)

    return name


def _write_member(tar: tarfile.TarFile, member: tarfile.TarInfo, name: str, stage: str) -> None:
    path = os.path.join(stage, *name.split("/"))
    if member.isdir():
        os.makedirs(path, exist_ok=True)
        return

    stream = tar.extractfile(member)
    if stream is None:
        raise tarfile.ReadError(f"missing data for {name}")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with stream, open(path, "wb") as output:
        shutil.copyfileobj(stream, output)


def extract_archive(archive_path: str, stage: str) -> None:
    """Extract a verified model archive into a staging folder after checking every entry."""
    archive_name = os.path.basename(archive_path)
    seen: set[str] = set()
    has_file = False
    try:
        with tarfile.open(archive_path, "r:xz") as tar:
            for member in tar:
                name = _checked_name(member, seen, archive_name)
                _write_member(tar, member, name, stage)
                has_file = has_file or member.isreg()
    except (tarfile.TarError, lzma.LZMAError, OSError, EOFError) as error:
        raise InstallError(f"the archive {archive_name} cannot be extracted: {error}") from error
    if not has_file:
        raise InstallError(f"the archive {archive_name} holds no files")


def install_pack(pack: ModelPack, archive_path: str, root: str) -> str:
    """Extract one verified archive into a staging folder and publish it without clobbering."""
    target = _model_path(root, pack.unpack_to)
    if os.path.lexists(target) and os.listdir(target):
        return target

    parent = os.path.dirname(target)
    os.makedirs(parent, exist_ok=True)
    stage = tempfile.mkdtemp(prefix=f".{os.path.basename(target)}.", dir=parent)
    try:
        extract_archive(archive_path, stage)
        if os.path.lexists(target):
            if os.path.islink(target) or not os.path.isdir(target) or os.listdir(target):
                raise InstallError(f"the destination {target} cannot be replaced without clobbering local files")
        os.rename(stage, target)
    finally:
        shutil.rmtree(stage, ignore_errors=True)

    return target


def install_models(packs: Sequence[ModelPack], archive_folder: str, root: str) -> list[str]:
    """Verify every missing pack, then extract and publish them without clobbering local models."""
    missing = missing_packs(packs, root)
    if not missing:
        return []
    if not os.path.isdir(archive_folder):
        raise InstallError(f"the archive folder is missing: {archive_folder}")

    archives: list[tuple[ModelPack, str]] = []
    for pack in missing:
        path = os.path.join(archive_folder, pack.archive_name)
        if not is_regular_file(path):
            raise InstallError(f"the archive {pack.archive_name} for {pack.identifier} is missing: {path}")
        _verify_archive(pack, path)
        archives.append((pack, path))

    return [install_pack(pack, path, root) for pack, path in archives]


def _download_packs(tag: str, packs: Sequence[ModelPack], folder: str,
                    run: Callable[..., subprocess.CompletedProcess]) -> None:
    for pack in packs:
        command = [GH, "release", "download", tag, "--dir", folder, "--pattern", pack.archive_name]
        completed = run(command, capture_output=True, text=True)
        if completed.returncode != 0:
            raise InstallError(f"could not download {pack.archive_name} from release {tag}: "
                               f"{completed.stderr.strip()}")


def main(argv: Sequence[str] | None = None,
         run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> int:
    """Install local model packs from a verified release index."""
    parser = argparse.ArgumentParser(prog="python tools/packaging/install_models.py",
                                     description="Install local model packs from a verified release index.")
    parser.add_argument("--index", default=RELEASE_FILE, help="the model release index to verify")
    parser.add_argument("--root", default=ROOT, help="the project folder unpack_to paths are relative to")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--archives", help="folder holding the downloaded release archives")
    source.add_argument("--download", action="store_true", help="fetch the archives with the GitHub CLI")
    arguments = parser.parse_args(argv)

    try:
        tag, packs = load_index(arguments.index)
        missing = missing_packs(packs, arguments.root)
        present = [pack for pack in packs if pack not in missing]
        for pack in present:
            print(f"present   {pack.unpack_to}")
        if not missing:
            print("no model packs to install")
            return 0
        if arguments.archives is not None:
            installed = install_models(missing, arguments.archives, arguments.root)
        else:
            with tempfile.TemporaryDirectory(prefix="freefall-models-download-") as folder:
                _download_packs(tag, missing, folder, run)
                installed = install_models(missing, folder, arguments.root)
    except (InstallError, OSError) as error:
        print(f"the model packs could not be installed: {error}", file=sys.stderr)
        return 1

    for path in installed:
        print(f"installed {path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
