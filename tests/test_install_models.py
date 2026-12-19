import hashlib
import io
import json
import os
import subprocess
import tarfile
from collections.abc import Callable
from pathlib import Path

import pytest

from tools.packaging import install_models

TAG = "models-v1"
BASE = f"https://github.com/owner/repo/releases/download/{TAG}"
Entries = list[tuple[str, str, bytes | str]]
MISSING = object()


class ForbiddenRun:
    def __call__(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise AssertionError(f"local installation ran a command: {command}")


class FakeDownload:
    def __init__(self, sources: dict[str, bytes]) -> None:
        self.sources = sources
        self.commands: list[list[str]] = []

    def __call__(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        self.commands.append(list(command))
        if command[:3] != ["gh", "release", "download"]:
            return subprocess.CompletedProcess(command, 1, "", "unexpected command")
        folder = Path(command[command.index("--dir") + 1])
        name = command[command.index("--pattern") + 1]
        content = self.sources.get(name)
        if content is None:
            return subprocess.CompletedProcess(command, 1, "", "not uploaded")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(content)

        return subprocess.CompletedProcess(command, 0, "", "")


def _write_tar_entries(path: Path, entries: Entries) -> None:
    with tarfile.open(path, "w:xz", format=tarfile.PAX_FORMAT) as tar:
        for name, kind, content in entries:
            info = tarfile.TarInfo(name)
            if kind == "dir":
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
            elif kind == "file":
                info.size = len(content)
                tar.addfile(info, io.BytesIO(content))
            elif kind in ("symlink", "hardlink"):
                info.type = tarfile.SYMTYPE if kind == "symlink" else tarfile.LNKTYPE
                info.linkname = str(content)
                tar.addfile(info)


def _write_named_archive(folder: Path, name: str, entries: Entries | None = None) -> tuple[str, str, int]:
    entries = entries if entries is not None else [
        ("weights.bin", "file", f"weights of {name}".encode()), ("nested", "dir", ""),
        ("nested/config.json", "file", b"{}")]
    folder.mkdir(parents=True, exist_ok=True)
    temporary = folder / f".{name}.tar.xz"
    _write_tar_entries(temporary, entries)
    checksum = hashlib.sha256(temporary.read_bytes()).hexdigest()
    target = folder / f"{name}-{checksum[:8]}.tar.xz"
    os.replace(temporary, target)

    return target.name, checksum, target.stat().st_size


def _item(name: str, archive_name: str, checksum: str, size: int) -> dict[str, object]:
    return {"id": f"models/{name}", "kind": "archive", "url": f"{BASE}/{archive_name}", "sha256": checksum,
            "bytes": size, "unpack_to": f"models/{name}", "required": True,
            "title": {"en": name, "es": name}}


def _add_pack(folder: Path, name: str, entries: Entries | None = None) -> tuple[dict[str, object], Path]:
    archive_name, checksum, size = _write_named_archive(folder, name, entries)

    return _item(name, archive_name, checksum, size), folder / archive_name


def _write_index(path: Path, items: list[dict[str, object]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"tag": TAG, "items": items}), encoding="utf-8")

    return path


def _index(tmp_path: Path, items: list[dict[str, object]]) -> Path:
    return _write_index(tmp_path / "data" / "models.release.json", items)


def _run_local(index: Path, root: Path, archives: Path,
               run: Callable[..., subprocess.CompletedProcess] | None = None) -> int:
    return install_models.main(["--index", str(index), "--root", str(root), "--archives", str(archives)],
                               run=ForbiddenRun() if run is None else run)


def _refused(tmp_path: Path, items: list[dict[str, object]]) -> tuple[int, Path]:
    root = tmp_path / "project"

    return _run_local(_index(tmp_path, items), root, tmp_path / "archives"), root


def test_local_archives_install_the_verified_packs_under_models(tmp_path: Path) -> None:
    archives, root = tmp_path / "archives", tmp_path / "project"
    selector, _archive = _add_pack(archives, "selector")
    prefilter, _archive = _add_pack(archives, "prefilter")

    code = _run_local(_index(tmp_path, [selector, prefilter]), root, archives)

    assert code == 0
    assert (root / "models" / "selector" / "weights.bin").read_bytes() == b"weights of selector"
    assert (root / "models" / "selector" / "nested" / "config.json").read_bytes() == b"{}"
    assert (root / "models" / "prefilter" / "weights.bin").read_bytes() == b"weights of prefilter"
    assert sorted(os.listdir(root / "models")) == ["prefilter", "selector"]


def test_an_existing_local_model_is_not_clobbered_or_downloaded(tmp_path: Path, capsys) -> None:
    archives, root = tmp_path / "archives", tmp_path / "project"
    selector, selector_archive = _add_pack(archives, "selector")
    prefilter, _archive = _add_pack(archives, "prefilter")
    selector_archive.unlink()
    local = root / "models" / "selector"
    local.mkdir(parents=True)
    (local / "weights.bin").write_bytes(b"local")

    code = _run_local(_index(tmp_path, [selector, prefilter]), root, archives)

    assert code == 0 and (local / "weights.bin").read_bytes() == b"local" and not (local / "nested").exists()
    assert (root / "models" / "prefilter" / "weights.bin").read_bytes() == b"weights of prefilter"
    assert "present   models/selector" in capsys.readouterr().out


def test_a_missing_index_fails_clearly_without_creating_models(tmp_path: Path, capsys) -> None:
    root = tmp_path / "project"

    code = _run_local(tmp_path / "missing.json", root, tmp_path / "archives")

    assert code == 1 and "missing" in capsys.readouterr().err and not root.exists()


@pytest.mark.parametrize(("tamper", "problem"), [
    (lambda path: path.write_bytes(b"x" * path.stat().st_size), "sha256"),
    (lambda path: path.write_bytes(path.read_bytes()[:-1]), "bytes"),
])
def test_a_tampered_archive_is_refused_before_any_install(
        tmp_path: Path, capsys, tamper: Callable[[Path], None], problem: str) -> None:
    archives = tmp_path / "archives"
    selector, _archive = _add_pack(archives, "selector")
    prefilter, prefilter_archive = _add_pack(archives, "prefilter")
    tamper(prefilter_archive)

    code, root = _refused(tmp_path, [selector, prefilter])

    assert code == 1 and problem in capsys.readouterr().err and not root.exists()


def test_a_missing_archive_fails_clearly_before_any_install(tmp_path: Path, capsys) -> None:
    archives = tmp_path / "archives"
    selector, _archive = _add_pack(archives, "selector")
    prefilter, prefilter_archive = _add_pack(archives, "prefilter")
    prefilter_archive.unlink()

    code, root = _refused(tmp_path, [selector, prefilter])

    error = capsys.readouterr().err
    assert code == 1 and "missing" in error and "prefilter" in error and not root.exists()


def test_download_mode_fetches_only_the_missing_archives_through_gh(tmp_path: Path) -> None:
    archives, root = tmp_path / "archives", tmp_path / "project"
    selector, selector_archive = _add_pack(archives, "selector")
    prefilter, prefilter_archive = _add_pack(archives, "prefilter")
    selector_archive.unlink()
    local = root / "models" / "selector"
    local.mkdir(parents=True)
    (local / "weights.bin").write_bytes(b"local")
    index = _index(tmp_path, [selector, prefilter])
    runner = FakeDownload({prefilter_archive.name: prefilter_archive.read_bytes()})

    code = install_models.main(["--index", str(index), "--root", str(root), "--download"], run=runner)

    assert code == 0 and len(runner.commands) == 1
    command = runner.commands[0]
    assert command[:4] == ["gh", "release", "download", TAG]
    assert command[command.index("--pattern") + 1] == prefilter_archive.name
    assert (local / "weights.bin").read_bytes() == b"local" and not (local / "nested").exists()
    assert (root / "models" / "prefilter" / "weights.bin").read_bytes() == b"weights of prefilter"


def test_a_refused_download_fails_clearly_without_damage(tmp_path: Path, capsys) -> None:
    selector, _archive = _add_pack(tmp_path / "archives", "selector")
    index, root = _index(tmp_path, [selector]), tmp_path / "project"

    code = install_models.main(["--index", str(index), "--root", str(root), "--download"], run=FakeDownload({}))

    error = capsys.readouterr().err
    assert code == 1 and "could not download" in error and "not uploaded" in error and not root.exists()


@pytest.mark.parametrize(("field", "invalid"), [
    ("kind", "file"), ("id", ""), ("id", "models/other"), ("unpack_to", "../outside"),
    ("unpack_to", "/absolute"), ("unpack_to", "models/../escape"), ("unpack_to", "other/selector"),
    ("sha256", "not-a-digest"), ("sha256", "A" * 64), ("bytes", 0), ("bytes", True), ("bytes", "12"),
    ("required", 1), ("title", {"en": "selector"}), ("title", "selector"),
    ("id", MISSING), ("kind", MISSING), ("url", MISSING), ("sha256", MISSING), ("bytes", MISSING),
    ("unpack_to", MISSING), ("required", MISSING), ("title", MISSING),
])
def test_invalid_index_fields_are_refused_without_damage(
        tmp_path: Path, capsys, field: str, invalid: object) -> None:
    selector, _archive = _add_pack(tmp_path / "archives", "selector")
    if invalid is MISSING:
        del selector[field]
    else:
        selector[field] = invalid

    code, root = _refused(tmp_path, [selector])

    assert code == 1 and "invalid" in capsys.readouterr().err and not root.exists()


@pytest.mark.parametrize("kind", ["tgz", "wrong_name", "other_host", "query", "repository"])
def test_archive_urls_must_match_the_release_format(tmp_path: Path, capsys, kind: str) -> None:
    selector, archive_path = _add_pack(tmp_path / "archives", "selector")
    checksum, name = selector["sha256"], archive_path.name
    assert isinstance(checksum, str)
    selector["url"] = {
        "tgz": f"{BASE}/{name.replace('.tar.xz', '.tgz')}",
        "wrong_name": f"{BASE}/prefilter-{checksum[:8]}.tar.xz",
        "other_host": f"https://example.org/selector-{checksum[:8]}.tar.xz",
        "query": f"{BASE}/{name}?download=1",
        "repository": f"https://github.com/../repo/releases/download/{TAG}/{name}",
    }[kind]

    code, root = _refused(tmp_path, [selector])

    assert code == 1 and "url" in capsys.readouterr().err and not root.exists()


def test_duplicate_ids_and_overlapping_destinations_are_refused(tmp_path: Path, capsys) -> None:
    archives = tmp_path / "archives"
    selector, _archive = _add_pack(archives, "selector")
    nested, _archive = _add_pack(archives, "child")
    nested["id"] = nested["unpack_to"] = "models/selector/child"

    for items, problem in (([selector, selector], "duplicate"), ([selector, nested], "overlapping")):
        code, root = _refused(tmp_path, items)
        assert code == 1 and problem in capsys.readouterr().err and not root.exists()


@pytest.mark.parametrize(("entries", "problem"), [
    ([("../escape", "file", b"bad")], "unsafe"), ([("/escape", "file", b"bad")], "unsafe"),
    ([("nested/../../escape", "file", b"bad")], "unsafe"), ([("./escape", "file", b"bad")], "unsafe"),
    ([("nested\\escape", "file", b"bad")], "unsafe"), ([("safe", "symlink", "../../escape")], "unsupported"),
    ([("safe", "hardlink", "weights.bin")], "unsupported"), ([], "holds no files"),
    ([("weights.bin", "file", b"one"), ("weights.bin", "file", b"two")], "repeats"),
])
def test_bad_archive_entries_are_refused_without_escaping(
        tmp_path: Path, capsys, entries: Entries, problem: str) -> None:
    selector, _archive = _add_pack(tmp_path / "archives", "selector", entries)

    code, root = _refused(tmp_path, [selector])

    assert code == 1 and problem in capsys.readouterr().err
    assert not (root / "models" / "selector").exists()
    assert not (tmp_path / "escape").exists() and not (root / "escape").exists()
    assert not (root / "models" / "selector" / "escape").exists()
    assert all(not name.startswith(".") for name in os.listdir(root / "models"))


def test_a_file_that_is_not_an_xz_archive_is_refused(tmp_path: Path, capsys) -> None:
    archives = tmp_path / "archives"
    archives.mkdir()
    content = b"not an archive"
    checksum = hashlib.sha256(content).hexdigest()
    name = f"selector-{checksum[:8]}.tar.xz"
    (archives / name).write_bytes(content)
    selector = _item("selector", name, checksum, len(content))

    code, root = _refused(tmp_path, [selector])

    assert code == 1 and "cannot be extracted" in capsys.readouterr().err
    assert not (root / "models" / "selector").exists()


def test_setup_script_uses_the_verified_installer_instead_of_tgz_archives() -> None:
    script = Path(__file__).resolve().parents[1] / "tools" / "scripts" / "setup_models.sh"
    text = script.read_text(encoding="utf-8")

    assert ".tgz" not in text and "models-v1" not in text and "gh release download" not in text
    assert "--clobber" not in text and "tools/packaging/install_models.py --download" in text
