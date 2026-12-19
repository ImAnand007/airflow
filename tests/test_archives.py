import lzma
import os
import tarfile
from pathlib import Path

import pytest

from tools.packaging import archives

EntrySignature = tuple[str, bytes | str, int, int, int, str, str, bytes, str]


def make_tree(root: Path) -> None:
    (root / "lib" / "python3.12").mkdir(parents=True)
    (root / "lib" / "python3.12" / "module.py").write_text("x = 1\n" * 2000)
    (root / "VERSION").write_text("0.2.0\n")
    os.symlink("VERSION", root / "VERSION-link")


def archive_signature(path: Path) -> list[EntrySignature]:
    """Every member's name, payload, metadata and link target in archive order."""
    signed: list[EntrySignature] = []
    with tarfile.open(path) as tar:
        for member in tar:
            stream = tar.extractfile(member) if member.isreg() else None
            payload = stream.read() if stream is not None else ""
            signed.append((member.name, payload, member.mode, member.mtime, member.uid,
                           member.uname, member.gname, member.type, member.linkname))
    return signed


def test_the_production_preset_is_level_six_without_extreme() -> None:
    assert archives.PRODUCTION_PRESET == 6
    assert archives.PRODUCTION_PRESET & lzma.PRESET_EXTREME == 0
    assert archives.LEGACY_EXTREME_PRESET & lzma.PRESET_EXTREME


def test_the_default_build_uses_the_production_preset(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    make_tree(tree)
    default = tmp_path / "default.tar.xz"
    production = tmp_path / "production.tar.xz"
    extreme = tmp_path / "extreme.tar.xz"

    archives.build_archive(str(tree), str(default))
    archives.build_archive(str(tree), str(production), preset=archives.PRODUCTION_PRESET)
    archives.build_archive(str(tree), str(extreme), preset=archives.LEGACY_EXTREME_PRESET)

    assert default.read_bytes() == production.read_bytes()
    assert default.read_bytes() != extreme.read_bytes()


@pytest.mark.parametrize("preset", [archives.PRODUCTION_PRESET, archives.LEGACY_EXTREME_PRESET],
                         ids=["production", "legacy-extreme"])
def test_repeated_builds_with_the_same_preset_are_byte_identical(tmp_path: Path, preset: int) -> None:
    tree = tmp_path / "tree"
    make_tree(tree)
    first = tmp_path / "first.tar.xz"
    second = tmp_path / "second.tar.xz"

    archives.build_archive(str(tree), str(first), preset=preset)
    archives.build_archive(str(tree), str(second), preset=preset)

    assert first.read_bytes() == second.read_bytes()


def test_both_presets_preserve_the_same_contents_and_metadata(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    make_tree(tree)
    production = tmp_path / "production.tar.xz"
    extreme = tmp_path / "extreme.tar.xz"

    archives.build_archive(str(tree), str(production))
    archives.build_archive(str(tree), str(extreme), preset=archives.LEGACY_EXTREME_PRESET)

    production_signature = archive_signature(production)
    assert archive_signature(extreme) == production_signature
    assert [entry[0] for entry in production_signature] == [
        "VERSION",
        "VERSION-link",
        "lib",
        "lib/python3.12",
        "lib/python3.12/module.py",
    ]
