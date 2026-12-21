from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass

import yaml

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from tools.packaging.archives import build_archive, digest_and_size
from tools.packaging.release import ROOT, release_version

RUNTIME_TITLE = {"es": "El motor", "en": "The engine"}
CORE_TITLE = {"es": "El núcleo", "en": "The core"}
MODEL_TITLES = {
    "selector": {"es": "El selector", "en": "The selector"},
    "prefilter": {"es": "El prefiltro", "en": "The prefilter"},
    "stt": {"es": "El oído (Parakeet)", "en": "The ear (Parakeet)"},
    "parakeet-tdt-0.6b-v3": {"es": "El oído (Parakeet)", "en": "The ear (Parakeet)"},
    "whisper-large-v3-turbo": {"es": "La segunda escucha (Whisper)", "en": "The second hearing (Whisper)"},
    "moonshine-streaming-tiny-es": {"es": "El oído chico (Moonshine)", "en": "The small ear (Moonshine)"},
    "moonshine-streaming-small-es": {"es": "El oído mediano (Moonshine)", "en": "The medium ear (Moonshine)"},
    "Earlybird-29M": {"es": "El oído en inglés (Earlybird)", "en": "The English ear (Earlybird)"},
    "cohere-transcribe-2.0-nano": {"es": "La segunda escucha (Cohere)", "en": "The second hearing (Cohere)"},
}


@dataclass(frozen=True)
class Model:
    identifier: str
    slug: str
    unpack_to: str
    required: bool
    title: dict[str, str]


PACKED_SPEECH = "stt"
ARCHIVE_SUFFIX = ".tar.xz"
ARCHIVE_DIGEST_PATTERN = re.compile(r"[0-9a-fA-F]{8,}\Z")


def project_models(root: str) -> list[str]:
    """The model names `data/models.lock.json` lists, sorted."""
    try:
        with open(os.path.join(root, "data", "models.lock.json"), encoding="utf-8") as file:
            return sorted((json.load(file).get("models") or {}))
    except (OSError, ValueError):
        return []


def public_models(root: str) -> dict[str, bool]:
    """{model id: required} for the speech models the core downloads, the default one first."""
    found: dict[str, bool] = {}
    stt = _read_yaml(os.path.join(root, "data", "stt.yaml"))
    _remember(found, (stt.get("multilingual") or {}).get("model"), True)
    _remember(found, (stt.get("last_resort") or {}).get("model"), False)
    second_hearing = stt.get("second_hearing") or {}
    _remember(found, second_hearing.get("model"), False)
    _remember(found, (second_hearing.get("no_torch") or {}).get("model"), False)

    languages = os.path.join(root, "data", "lang")
    for name in sorted(os.listdir(languages)) if os.path.isdir(languages) else []:
        if not name.endswith(".yaml"):
            continue
        _remember(found, (_read_yaml(os.path.join(languages, name)).get("stt") or {}).get("model"), False)
    return found


def _remember(found: dict[str, bool], model_id: object, required: bool) -> None:
    if isinstance(model_id, str) and model_id and model_id not in found:
        found[model_id] = required


def _read_yaml(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as file:
            return yaml.safe_load(file) or {}
    except OSError:
        return {}


def catalogue(root: str) -> list[Model]:
    """Every model of the release: the project's own first, then the public speech models."""
    models = [Model(f"models/{slug}", slug, f"models/{slug}", True, title_for(slug))
              for slug in project_models(root)]
    known = {model.slug for model in models}
    for model_id, required in sorted(public_models(root).items()):
        slug = model_id.rsplit("/", 1)[-1]
        if slug in known or (required and PACKED_SPEECH in known):
            continue                                   # the speech model ships packed: the published one is not fetched
        models.append(Model(f"models/{slug}", slug, f"models/{slug}", required, title_for(slug)))
    return models


def title_for(slug: str) -> dict[str, str]:
    """The Spanish and English title of a model, its slug when nothing better is written."""
    return MODEL_TITLES.get(slug) or {"es": slug, "en": slug}


def _is_model_archive(name: str, slug: str) -> bool:
    if name == f"{slug}{ARCHIVE_SUFFIX}":
        return True
    prefix = f"{slug}-"
    if not name.startswith(prefix) or not name.endswith(ARCHIVE_SUFFIX):
        return False

    digest = name[len(prefix):-len(ARCHIVE_SUFFIX)]

    return ARCHIVE_DIGEST_PATTERN.fullmatch(digest) is not None


def find_archive(folder: str, slug: str) -> str | None:
    """The one archive of a model in the release folder."""
    if not os.path.isdir(folder):
        return None

    found = sorted(
        os.path.join(folder, name)
        for name in os.listdir(folder)
        if _is_model_archive(name, slug)
    )
    if not found:
        return None
    if len(found) > 1:
        names = ", ".join(os.path.basename(path) for path in found)
        raise FileNotFoundError(f"more than one archive for model {slug}: {names}")

    return found[0]


def pack_models(models_folder: str, folder: str, slugs: Sequence[str]) -> list[str]:
    """Archive the named model folders under `models_folder` into the release folder, content named."""
    written: list[str] = []
    if not os.path.isdir(models_folder):
        return written
    for slug in sorted(slugs):
        source = os.path.join(models_folder, slug)
        if not os.path.isdir(source):
            continue
        temporary = os.path.join(folder, f".{slug}.tar.xz")
        build_archive(source, temporary)
        checksum, _size = digest_and_size(temporary)
        target = os.path.join(folder, f"{slug}-{checksum[:8]}.tar.xz")
        os.replace(temporary, target)
        written.append(target)
    return written


def model_item(folder: str, model: Model) -> dict | None:
    """The manifest entry for a model whose archive is in the folder, or None when it is absent."""
    archive = find_archive(folder, model.slug)
    if archive is None:
        return None
    checksum, size = digest_and_size(archive)
    return {"id": model.identifier, "kind": "archive", "url": os.path.basename(archive),
            "sha256": checksum, "bytes": size, "unpack_to": model.unpack_to,
            "required": model.required, "title": model.title}


def runtime_item(folder: str) -> dict:
    """The manifest entry for the runtime archive, which every release carries."""
    archive = only_runtime_archive(folder)
    checksum, size = digest_and_size(archive)
    return {"id": "runtime", "kind": "archive", "url": os.path.basename(archive),
            "sha256": checksum, "bytes": size, "unpack_to": "runtime",
            "required": True, "title": RUNTIME_TITLE}


def only_runtime_archive(folder: str) -> str:
    """The one `runtime-*.tar.xz` a release folder holds, whose name carries its build key."""
    found = sorted(glob.glob(os.path.join(folder, "runtime-*.tar.xz")))
    if not found:
        raise FileNotFoundError(f"no runtime archive in {folder}")
    if len(found) > 1:
        raise FileNotFoundError("more than one runtime archive: "
                                + ", ".join(os.path.basename(path) for path in found))
    return found[0]


def core_item(folder: str, release: str) -> dict:
    """The manifest entry for the core archive, which every release carries."""
    archive = os.path.join(folder, f"core-{release}.tar.xz")
    if not os.path.isfile(archive):
        raise FileNotFoundError(f"no core archive at {archive}")
    checksum, size = digest_and_size(archive)
    return {"id": "core", "kind": "archive", "url": os.path.basename(archive),
            "sha256": checksum, "bytes": size, "unpack_to": "core",
            "required": True, "title": CORE_TITLE}


def published_models(root: str) -> list[dict] | None:
    """The model items the owner published, or None when no release file is written yet."""
    path = os.path.join(root, "data", "models.release.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as file:
        return list(json.load(file)["items"])


def models_items(root: str, folder: str, local_models: bool = False) -> list[dict]:
    """The model items: the published ones as they are, else the archives found in the folder."""
    published = None if local_models else published_models(root)
    if published is not None:
        return published
    items: list[dict] = []
    missing = []
    for model in catalogue(root):
        item = model_item(folder, model)
        if item is None:
            if model.required:
                missing.append(model.slug)
            continue
        items.append(item)
    if missing:
        raise FileNotFoundError("required model archives are missing: " + ", ".join(missing))
    return items


def build_manifest(root: str, folder: str, release: str, local_models: bool = False) -> dict:
    """The manifest of a release folder: the runtime, the core, then the models."""
    items = [runtime_item(folder), core_item(folder, release)]
    items.extend(models_items(root, folder, local_models))
    return {"version": 1, "release": release, "items": items}


def write_manifest(document: dict, out: str) -> str:
    """Write the manifest, one key per line, and return the path written."""
    with open(out, "w", encoding="utf-8") as file:
        json.dump(document, file, indent=1)
        file.write("\n")
    return out


def main(argv: Sequence[str] | None = None, root: str = ROOT) -> int:
    parser = argparse.ArgumentParser(prog="python tools/packaging/build_manifest.py",
                                     description="Write manifest.json for a release folder.")
    parser.add_argument("--folder", required=True, help="release folder holding the archives")
    parser.add_argument("--release", default=release_version())
    parser.add_argument("--models", default=None, help="folder whose release models are archived first")
    parser.add_argument("--local-models", action="store_true",
                        help="list local model archives instead of published model addresses")
    parser.add_argument("--out", default=None, help="manifest path (default: <folder>/manifest.json)")
    arguments = parser.parse_args(argv)

    folder = os.path.abspath(arguments.folder)
    if not os.path.isdir(folder):
        print(f"the release folder does not exist: {folder}", file=sys.stderr)
        return 1

    try:
        if arguments.models:
            slugs = [model.slug for model in catalogue(root)]
            for archive in pack_models(os.path.abspath(arguments.models), folder, slugs):
                print(f"packed   {archive}")
        document = build_manifest(root, folder, arguments.release, local_models=arguments.local_models)
    except FileNotFoundError as error:
        print(error, file=sys.stderr)
        return 1

    path = write_manifest(document, arguments.out or os.path.join(folder, "manifest.json"))
    print(f"manifest {path}   {len(document['items'])} items")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
