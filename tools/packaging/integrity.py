from __future__ import annotations

import glob
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from tools.packaging.archives import digest_and_size

MANIFEST = "manifest.json"
CHECKSUMS = "SHA256SUMS"
RUNTIME_PATTERN = "runtime-*-macos-arm64.tar.xz"
DMG_GLOB = "Freefall-*.dmg"
CORE_GLOB = "core-*.tar.xz"
MAXIMUM_SIZE = (1 << 63) - 1
RELATIVE_PATH = re.compile(r"[A-Za-z0-9_.+@-]+(?:/[A-Za-z0-9_.+@-]+)*\Z")
SHA256 = re.compile(r"[0-9a-fA-F]{64}\Z")
CHECKSUM_LINE = re.compile(r"([0-9a-f]{64}) [ *]([^\s]+)\Z")


@dataclass(frozen=True)
class ReleaseAssets:
    folder: str
    dmg: str
    runtime: str
    core: str


def is_regular_file(path: str) -> bool:
    """Accept regular files only, never symbolic links."""
    return not os.path.islink(path) and os.path.isfile(path)


def is_relative_path(path: object) -> bool:
    """Match the setup client's relative path rules."""
    return (isinstance(path, str) and RELATIVE_PATH.fullmatch(path) is not None
            and all(part not in (".", "..") for part in path.split("/")))


def is_local_filename(name: object) -> bool:
    """Accept one safe filename inside the release folder."""
    return is_relative_path(name) and "/" not in name


def is_remote_address(address: object) -> bool:
    """Accept the HTTPS model addresses supported by setup."""
    if not isinstance(address, str):
        return False
    try:
        parsed = urlsplit(address)
        return (parsed.scheme == "https" and bool(parsed.hostname) and parsed.username is None
                and parsed.password is None and not parsed.query and not parsed.fragment
                and not any(character.isspace() for character in address))
    except ValueError:
        return False


def asset_problems(folder: str, release: str) -> list[str]:
    """Check the release contains exactly the named regular assets."""
    wanted = (("disk image", DMG_GLOB, f"Freefall-{release}.dmg"),
              ("runtime archive", RUNTIME_PATTERN, None),
              ("core archive", CORE_GLOB, f"core-{release}.tar.xz"))
    problems: list[str] = []
    for description, pattern, expected in wanted:
        found = sorted(glob.glob(os.path.join(folder, pattern)))
        if len(found) != 1:
            problems.append(f"the release folder must hold exactly one {description} matching {pattern}, found {len(found)}")
        elif expected is not None and os.path.basename(found[0]) != expected:
            problems.append(f"the {description} must be named {expected}, found {os.path.basename(found[0])}")
        elif not is_regular_file(found[0]):
            problems.append(f"the {description} is not a regular file")
    return problems


def named_assets(folder: str, release: str) -> ReleaseAssets:
    """Find the assets after their names have been checked."""
    return ReleaseAssets(folder, sorted(glob.glob(os.path.join(folder, DMG_GLOB)))[0],
                         sorted(glob.glob(os.path.join(folder, RUNTIME_PATTERN)))[0],
                         sorted(glob.glob(os.path.join(folder, CORE_GLOB)))[0])


def read_manifest(folder: str) -> dict[str, object] | None:
    """Read a regular manifest file, or return None when invalid."""
    path = os.path.join(folder, MANIFEST)
    if not is_regular_file(path):
        return None
    try:
        with open(path, encoding="utf-8") as file:
            document = json.load(file)
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) else None


def item_problems(folder: str, index: int, item: object) -> list[str]:
    """Validate one setup item and any local file it names."""
    prefix = f"{MANIFEST} items[{index}]"
    if not isinstance(item, Mapping):
        return [f"{prefix} is not an item"]
    identifier, kind, url = item.get("id"), item.get("kind"), item.get("url")
    checksum, size, destination = item.get("sha256"), item.get("bytes"), item.get("unpack_to")
    required, title = item.get("required"), item.get("title")
    valid_title = (isinstance(title, Mapping) and all(isinstance(key, str) and isinstance(value, str)
                   for key, value in title.items()) and all(title.get(language) for language in ("es", "en")))
    valid_destination = (is_relative_path(destination) and
                         (destination.startswith("models/") or
                          (destination in ("runtime", "core") and kind == "archive" and required is True)))
    if not (isinstance(identifier, str) and identifier and kind in ("archive", "file")
            and (is_local_filename(url) or is_remote_address(url)) and isinstance(checksum, str)
            and SHA256.fullmatch(checksum) and type(size) is int and 0 <= size <= MAXIMUM_SIZE
            and type(required) is bool and valid_title and valid_destination):
        return [f"{prefix} has invalid setup fields"]
    if is_remote_address(url):
        return []
    path = os.path.join(folder, url)
    if not is_regular_file(path):
        return [f"{prefix} names {url}, which is not a regular file in the release folder"]
    try:
        actual_checksum, actual_size = digest_and_size(path)
    except OSError:
        return [f"{prefix} names {url}, which cannot be read"]
    problems = []
    if checksum.lower() != actual_checksum:
        problems.append(f"{prefix} ({url}) sha256 does not match the file")
    if size != actual_size:
        problems.append(f"{prefix} ({url}) bytes does not match the file")
    return problems


def manifest_problems(assets: ReleaseAssets, release: str, document: Mapping[str, object] | None) -> list[str]:
    """Validate the setup schema and the exact runtime and core archives."""
    if document is None:
        return [f"{MANIFEST} is missing or cannot be read"]
    problems: list[str] = []
    if type(document.get("version")) is not int or document.get("version") != 1:
        problems.append(f"{MANIFEST} must be version 1")
    if not isinstance(document.get("release"), str) or not release or document.get("release") != release:
        problems.append(f"{MANIFEST} is for release {document.get('release')}, not {release}")
    items = document.get("items")
    if not isinstance(items, list) or not items:
        return problems + [f"{MANIFEST} lists no items"]
    for index, item in enumerate(items):
        problems.extend(item_problems(assets.folder, index, item))
    valid_items = [item for item in items if isinstance(item, Mapping)]
    ids = [item.get("id") for item in valid_items if isinstance(item.get("id"), str)]
    destinations = [item.get("unpack_to").lower() for item in valid_items
                    if isinstance(item.get("unpack_to"), str)]
    if len(ids) != len(set(ids)) or any(
        left == right or left.startswith(right + "/") or right.startswith(left + "/")
        for index, left in enumerate(destinations) for right in destinations[index + 1:]
    ):
        problems.append(f"{MANIFEST} has duplicate ids or overlapping destinations")
    sizes = [item.get("bytes") for item in valid_items if type(item.get("bytes")) is int]
    if sum(sizes) > MAXIMUM_SIZE:
        problems.append(f"{MANIFEST} total bytes exceeds the setup limit")
    for identifier, asset in (("runtime", assets.runtime), ("core", assets.core)):
        expected = [item for item in valid_items if item.get("id") == identifier]
        references = [item for item in valid_items if item.get("url") == os.path.basename(asset)]
        if (len(expected) != 1 or expected[0].get("unpack_to") != identifier
                or expected[0].get("url") != os.path.basename(asset)
                or expected[0].get("kind") != "archive" or expected[0].get("required") is not True
                or len(references) != 1):
            problems.append(f"{MANIFEST} does not list the expected {identifier} archive")
    return problems


def read_checksums(path: str) -> dict[str, str] | None:
    """Read unique, well-formed shasum entries from a regular file."""
    if not is_regular_file(path):
        return None
    try:
        with open(path, encoding="utf-8") as file:
            lines = file.read().splitlines()
    except (OSError, ValueError):
        return None
    listed: dict[str, str] = {}
    for line in lines:
        match = CHECKSUM_LINE.fullmatch(line)
        if match is None:
            return None
        checksum, name = match.groups()
        if not is_local_filename(name) or name in listed:
            return None
        listed[name] = checksum.lower()
    return listed


def checksum_problems(assets: ReleaseAssets) -> list[str]:
    """Check the exact checksum entries against regular release files."""
    listed = read_checksums(os.path.join(assets.folder, CHECKSUMS))
    if listed is None:
        return [f"{CHECKSUMS} is missing, malformed or cannot be read"]
    required = {MANIFEST: "manifest", os.path.basename(assets.dmg): "disk image",
                os.path.basename(assets.runtime): "runtime archive", os.path.basename(assets.core): "core archive"}
    problems: list[str] = []
    for name in sorted(set(required) | set(listed)):
        if name not in listed:
            problems.append(f"{CHECKSUMS} does not list the {required[name]}")
        elif name not in required:
            problems.append(f"{CHECKSUMS} lists unexpected file {name}")
        elif not is_regular_file(os.path.join(assets.folder, name)):
            problems.append(f"{CHECKSUMS} lists {name}, which is not a regular file")
        else:
            try:
                checksum, _ = digest_and_size(os.path.join(assets.folder, name))
            except OSError:
                problems.append(f"{CHECKSUMS} lists {name}, which cannot be read")
                continue
            if listed[name] != checksum:
                problems.append(f"{CHECKSUMS} digest for {name} does not match the file")
    return problems
