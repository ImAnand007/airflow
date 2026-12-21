from __future__ import annotations

from pathlib import Path

import pytest

from tools.packaging import build_manifest


def write(path: Path, content: bytes) -> Path:
    path.write_bytes(content)
    return path


def test_two_archives_for_the_same_model_raise_a_clear_error(tmp_path: Path) -> None:
    first = write(tmp_path / "selector-aaaaaaaa.tar.xz", b"first")
    second = write(tmp_path / "selector-bbbbbbbb.tar.xz", b"second")

    with pytest.raises(FileNotFoundError, match="more than one archive for model selector") as error:
        build_manifest.find_archive(str(tmp_path), "selector")

    assert first.name in str(error.value)
    assert second.name in str(error.value)
    assert first.read_bytes() == b"first"
    assert second.read_bytes() == b"second"


def test_a_plain_archive_alongside_a_digest_archive_is_ambiguous(tmp_path: Path) -> None:
    write(tmp_path / "selector.tar.xz", b"plain")
    write(tmp_path / "selector-aaaaaaaa.tar.xz", b"digest")

    with pytest.raises(FileNotFoundError, match="more than one archive for model selector"):
        build_manifest.find_archive(str(tmp_path), "selector")


def test_archives_of_overlapping_slugs_are_kept_apart(tmp_path: Path) -> None:
    selector = write(tmp_path / "selector-aaaaaaaa.tar.xz", b"selector")
    extra = write(tmp_path / "selector-extra-bbbbbbbb.tar.xz", b"extra")
    plain = write(tmp_path / "selector-plain.tar.xz", b"plain")

    assert build_manifest.find_archive(str(tmp_path), "selector") == str(selector)
    assert build_manifest.find_archive(str(tmp_path), "selector-extra") == str(extra)
    assert build_manifest.find_archive(str(tmp_path), "selector-plain") == str(plain)


def test_packing_keeps_an_older_archive_for_the_same_model(tmp_path: Path) -> None:
    models = tmp_path / "models"
    (models / "selector").mkdir(parents=True)
    (models / "selector" / "weights.bin").write_bytes(b"weights")
    release = tmp_path / "release"
    release.mkdir()
    stale = write(release / "selector-aaaaaaaa.tar.xz", b"stale archive")

    written = build_manifest.pack_models(str(models), str(release), ["selector"])

    assert len(written) == 1 and written[0] != str(stale)
    assert stale.read_bytes() == b"stale archive"
    with pytest.raises(FileNotFoundError, match="more than one archive for model selector"):
        build_manifest.find_archive(str(release), "selector")
