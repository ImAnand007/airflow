import hashlib
import json
import os

import pytest

from tools.packaging import build_manifest
from tools.packaging.archives import digest_and_size

RUNTIME_ARCHIVE = "runtime-0123456789ab-macos-arm64.tar.xz"
CORE_ARCHIVE = "core-0.2.0.tar.xz"


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def release(tmp_path):
    """A project tree with the model lists and a folder with the archives a release carries."""
    root = tmp_path / "project"
    write(root / "data" / "models.lock.json",
          json.dumps({"models": {"selector": {"files": {}}, "prefilter": {"files": {}}}}))
    write(root / "data" / "stt.yaml",
          "multilingual:\n  model: mlx-community/parakeet-tdt-0.6b-v3\n"
          "last_resort:\n  model: mlx-community/whisper-large-v3-turbo\n")
    write(root / "data" / "lang" / "es.yaml", "stt:\n  model: moonshine-ai/moonshine-streaming-tiny-es\n")
    write(root / "data" / "lang" / "en.yaml", "stt:\n  model: sahilmahendrakar/Earlybird-29M\n")

    folder = tmp_path / "release"
    folder.mkdir()
    for name in (RUNTIME_ARCHIVE, CORE_ARCHIVE, "selector-aaaaaaaa.tar.xz",
                 "prefilter-bbbbbbbb.tar.xz", "parakeet-tdt-0.6b-v3-cccccccc.tar.xz"):
        (folder / name).write_bytes(b"archive of " + name.encode())
    return {"root": root, "folder": folder}


def test_the_manifest_lists_the_runtime_and_the_core_first_with_their_digests(release):
    document = build_manifest.build_manifest(str(release["root"]), str(release["folder"]), "0.2.0")

    assert document["version"] == 1 and document["release"] == "0.2.0"

    runtime = document["items"][0]
    checksum, size = digest_and_size(str(release["folder"] / RUNTIME_ARCHIVE))
    assert runtime == {"id": "runtime", "kind": "archive", "url": RUNTIME_ARCHIVE, "sha256": checksum,
                       "bytes": size, "unpack_to": "runtime", "required": True,
                       "title": {"es": "El motor", "en": "The engine"}}

    core = document["items"][1]
    checksum, size = digest_and_size(str(release["folder"] / CORE_ARCHIVE))
    assert core == {"id": "core", "kind": "archive", "url": CORE_ARCHIVE, "sha256": checksum,
                    "bytes": size, "unpack_to": "core", "required": True,
                    "title": {"es": "El núcleo", "en": "The core"}}


def test_every_url_is_relative_and_every_item_carries_a_title(release):
    document = build_manifest.build_manifest(str(release["root"]), str(release["folder"]), "0.2.0")

    for item in document["items"]:
        assert "/" not in item["url"] and not os.path.isabs(item["url"])
        assert item["kind"] == "archive" and len(item["sha256"]) == 64
        assert item["title"]["es"] and item["title"]["en"]
        assert isinstance(item["bytes"], int) and item["bytes"] > 0


def test_the_project_models_and_the_default_speech_model_are_required(release):
    document = build_manifest.build_manifest(str(release["root"]), str(release["folder"]), "0.2.0")
    by_id = {item["id"]: item for item in document["items"]}

    assert by_id["models/selector"]["required"] is True
    assert by_id["models/prefilter"]["required"] is True
    assert by_id["models/parakeet-tdt-0.6b-v3"]["required"] is True
    assert by_id["models/parakeet-tdt-0.6b-v3"]["unpack_to"] == "models/parakeet-tdt-0.6b-v3"


def test_an_optional_model_without_an_archive_is_left_out(release):
    document = build_manifest.build_manifest(str(release["root"]), str(release["folder"]), "0.2.0")
    ids = {item["id"] for item in document["items"]}

    assert "models/moonshine-streaming-tiny-es" not in ids      # no archive is a light release, not an error
    assert "models/whisper-large-v3-turbo" not in ids


def test_a_required_model_without_an_archive_fails_and_names_it(release):
    os.remove(release["folder"] / "selector-aaaaaaaa.tar.xz")

    with pytest.raises(FileNotFoundError, match="selector"):
        build_manifest.build_manifest(str(release["root"]), str(release["folder"]), "0.2.0")


def test_a_missing_runtime_archive_fails(release):
    os.remove(release["folder"] / RUNTIME_ARCHIVE)

    with pytest.raises(FileNotFoundError, match="runtime"):
        build_manifest.build_manifest(str(release["root"]), str(release["folder"]), "0.2.0")


def test_two_runtime_archives_fail(release):
    (release["folder"] / "runtime-ffffffffffff-macos-arm64.tar.xz").write_bytes(b"another")

    with pytest.raises(FileNotFoundError, match="more than one"):
        build_manifest.build_manifest(str(release["root"]), str(release["folder"]), "0.2.0")


def test_a_missing_core_archive_fails(release):
    os.remove(release["folder"] / CORE_ARCHIVE)

    with pytest.raises(FileNotFoundError, match="core"):
        build_manifest.build_manifest(str(release["root"]), str(release["folder"]), "0.2.0")


def test_the_published_models_are_copied_with_their_absolute_addresses(release):
    base = "https://github.com/owner/repo/releases/download/models-v1"
    published = [
        {"id": "models/selector", "kind": "archive", "url": f"{base}/selector-aaaaaaaa.tar.xz",
         "sha256": "a" * 64, "bytes": 12, "unpack_to": "models/selector", "required": True,
         "title": {"es": "El selector", "en": "The selector"}},
        {"id": "models/stt", "kind": "archive", "url": f"{base}/stt-bbbbbbbb.tar.xz",
         "sha256": "b" * 64, "bytes": 34, "unpack_to": "models/stt", "required": True,
         "title": {"es": "El oído (Parakeet)", "en": "The ear (Parakeet)"}},
    ]
    write(release["root"] / "data" / "models.release.json", json.dumps({"tag": "models-v1", "items": published}))

    document = build_manifest.build_manifest(str(release["root"]), str(release["folder"]), "0.2.0")

    assert document["items"][2:] == published
    assert document["items"][2]["url"].startswith("https://")


def test_without_the_release_file_the_archives_in_the_folder_are_listed(release):
    document = build_manifest.build_manifest(str(release["root"]), str(release["folder"]), "0.2.0")
    ids = {item["id"] for item in document["items"]}

    assert "models/selector" in ids and "models/parakeet-tdt-0.6b-v3" in ids


def test_the_public_speech_models_are_read_from_the_project(release):
    models = build_manifest.public_models(str(release["root"]))

    assert models["mlx-community/parakeet-tdt-0.6b-v3"] is True
    assert models["mlx-community/whisper-large-v3-turbo"] is False
    assert models["moonshine-ai/moonshine-streaming-tiny-es"] is False


def test_packing_a_model_names_its_archive_after_its_content(release, tmp_path):
    models = tmp_path / "models"
    write(models / "selector" / "weights.bin", "weights")
    write(models / "selector" / "config.json", "{}")

    written = build_manifest.pack_models(str(models), str(release["folder"]), ["selector"])

    name = os.path.basename(written[0])
    checksum, _size = digest_and_size(written[0])
    assert name == f"selector-{checksum[:8]}.tar.xz" and not name.startswith(".")


def test_the_manifest_file_ends_with_a_newline(tmp_path):
    path = tmp_path / "manifest.json"

    build_manifest.write_manifest({"version": 1, "release": "0.2.0", "items": []}, str(path))

    text = path.read_text()
    assert text.endswith("\n") and json.loads(text)["version"] == 1


def test_the_digest_of_the_manifest_matches_the_file_on_disk(release):
    document = build_manifest.build_manifest(str(release["root"]), str(release["folder"]), "0.2.0")
    item = next(i for i in document["items"] if i["id"] == "models/selector")

    body = (release["folder"] / item["url"]).read_bytes()

    assert item["sha256"] == hashlib.sha256(body).hexdigest()


def test_a_release_with_the_speech_model_packed_does_not_ask_for_the_published_one(release):
    root = release["root"]
    write(root / "data" / "models.lock.json",
          json.dumps({"models": {"selector": {"files": {}}, "prefilter": {"files": {}}, "stt": {"files": {}}}}))

    slugs = [model.slug for model in build_manifest.catalogue(str(root))]

    assert "stt" in slugs and "parakeet-tdt-0.6b-v3" not in slugs        # 749 MB packed, not 2.5 GB published
    assert "whisper-large-v3-turbo" in slugs                              # what is only fetched on demand stays listed
