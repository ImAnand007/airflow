from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Mapping, Sequence
from typing import TypeGuard

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from tools.packaging.build_manifest import Model, catalogue
from tools.packaging.publication import GitHub, REPOSITORY_PATTERN, github_metadata, publication_problems
from tools.packaging.publish_models import ARCHIVE_SUFFIX, DOWNLOAD_BASE
from tools.packaging.release import ROOT

RELEASE_FILE = os.path.join("data", "models.release.json")
PUBLISH_COMMAND = "python tools/packaging/publish_models.py --tag"
DEFAULT_MODEL_TAG = "models-v1"
TAG_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
PACKED_MODELS = {"selector", "prefilter", "stt"}
SIGNING_SECRETS = (
    "MACOS_CERTIFICATE_P12_BASE64",
    "MACOS_CERTIFICATE_PASSWORD",
    "NOTARY_KEY_P8_BASE64",
    "NOTARY_KEY_ID",
    "NOTARY_ISSUER_ID",
)


def required_models(root: str) -> list[Model]:
    """The models a release cannot start without: the packed project models and the speech model."""
    return [model for model in catalogue(root) if model.required]


def missing_signing_secrets(environment: Mapping[str, str]) -> list[str]:
    """The signing and notary secrets of a release that the environment does not carry."""
    return [name for name in SIGNING_SECRETS if environment.get(name) != "true"]


def read_release_document(root: str) -> dict[str, object] | None:
    """The published models document, or None when its file is absent or cannot be read."""
    path = os.path.join(root, RELEASE_FILE)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as file:
            document = json.load(file)
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) else None


def model_problems(root: str, document: Mapping[str, object] | None) -> list[str]:
    """Everything wrong with the published models before a release is packaged."""
    if document is None:
        return [f"{RELEASE_FILE} is missing or cannot be read"]

    items = document.get("items")
    if not isinstance(items, list):
        return [f"{RELEASE_FILE} lists no items"]

    tag = document.get("tag")
    if not _is_tag(tag):
        return [f"{RELEASE_FILE} has no valid release tag"]

    models = {model.identifier: model for model in required_models(root)}
    if not PACKED_MODELS.issubset(model.slug for model in models.values()):
        return ["data/models.lock.json must include selector, prefilter and stt"]

    problems: list[str] = []
    for index, item in enumerate(items):
        identifier = item.get("id") if isinstance(item, dict) else None
        if not isinstance(identifier, str) or identifier not in models:
            problems.append(f"{RELEASE_FILE} items[{index}] has an invalid, unknown or duplicate id")
            continue

        problems.extend(item_problems(models.pop(identifier), item, tag))

    problems.extend(f"{RELEASE_FILE} does not list the required model {identifier}" for identifier in models)

    return problems


def item_problems(model: Model, item: Mapping[str, object], tag: str) -> list[str]:
    """Every field of one published model that does not match what the release needs."""
    url = item.get("url")
    checksum = item.get("sha256")
    problems: list[str] = []
    if item.get("kind") != "archive":
        problems.append(f"{model.identifier} must have kind archive")
    if not _has_titles(item.get("title")):
        problems.append(f"{model.identifier} must have a title in Spanish and English")
    if item.get("unpack_to") != model.unpack_to:
        problems.append(f"{model.identifier} unpack_to must be {model.unpack_to}")
    if item.get("required") is not True:
        problems.append(f"{model.identifier} is not marked required")
    if not isinstance(checksum, str) or not re.fullmatch(r"[0-9a-f]{64}", checksum):
        problems.append(f"{model.identifier} has no valid sha256")
    elif not _is_archive_url(url, tag, f"{model.slug}-{checksum[:8]}{ARCHIVE_SUFFIX}"):
        problems.append(f"{model.identifier} url must match the tag, slug and sha256 archive name")
    if not is_positive_size(item.get("bytes")):
        problems.append(f"{model.identifier} has no valid size in bytes")

    return problems


def _has_titles(titles: object) -> bool:
    return isinstance(titles, dict) and all(
        isinstance(titles.get(language), str) and titles[language].strip() for language in ("en", "es")
    )


def _is_tag(tag: object) -> TypeGuard[str]:
    return isinstance(tag, str) and TAG_PATTERN.fullmatch(tag) is not None


def _is_archive_url(url: object, tag: str, name: str) -> bool:
    suffix = f"/releases/download/{tag}/{name}"
    pattern = rf"{re.escape(DOWNLOAD_BASE)}/{REPOSITORY_PATTERN.pattern}{re.escape(suffix)}"

    return isinstance(url, str) and re.fullmatch(pattern, url) is not None


def is_positive_size(value: object) -> bool:
    """Whether the value is a file size in bytes, never a boolean or a string."""
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def refresh_instruction(document: Mapping[str, object] | None) -> str:
    """The command that publishes the models a release needs, naming the tag already published."""
    tag = document.get("tag") if isinstance(document, dict) else None
    return (f"refresh {RELEASE_FILE} with the models the release needs: "
            f"{PUBLISH_COMMAND} {tag if _is_tag(tag) else DEFAULT_MODEL_TAG}")


def main(argv: Sequence[str] | None = None, environment: Mapping[str, str] = os.environ,
         github: GitHub = github_metadata) -> int:
    """Block packaging unless signing is configured and every model is available."""
    parser = argparse.ArgumentParser(prog="python tools/packaging/preflight.py",
                                     description="Check a release is signed for and its models are published.")
    parser.add_argument("--root", default=ROOT, help="the project root the release is built from")
    arguments = parser.parse_args(argv)

    document = read_release_document(arguments.root)
    secret_problems = [f"the release secrets are not set: {name}" for name in missing_signing_secrets(environment)]
    model_errors = model_problems(arguments.root, document)
    if not model_errors and document is not None:
        model_errors = publication_problems(document, environment.get("GITHUB_REPOSITORY", ""), github)

    problems = secret_problems + model_errors

    if not problems:
        print("preflight  the release is signed for and its models are published")
        return 0

    for problem in problems:
        print(f"::error::{problem}", file=sys.stderr)

    if secret_problems:
        print("set all five release secrets (documentation/RELEASING.md)", file=sys.stderr)
    if model_errors:
        print(refresh_instruction(document), file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
