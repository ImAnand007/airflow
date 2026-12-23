import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
from dataclasses import dataclass
from pathlib import Path

import pytest

import transcription
from tools.packaging import publicmodels

REPOSITORY = Path(__file__).resolve().parents[2]
SETUP_SCRIPT = REPOSITORY / "tools" / "scripts" / "setup_models.sh"
INSTALLER = REPOSITORY / "tools" / "packaging" / "install_models.py"
PACKS = ("selector", "prefilter", "stt")
TAG = "models-v1"
PUBLIC_MODELS = "tools/packaging/publicmodels.py"
BASE = f"https://github.com/owner/repo/releases/download/{TAG}"
PYTHON_WRAPPER = """#!/bin/sh
printf '%s\\n' "$*" >> "$FAKE_CALL_LOG"
if [ "$1" = "tools/packaging/install_models.py" ]; then
  shift
  exec "$FAKE_REAL_PYTHON" "$FAKE_INSTALLER" --root "$FAKE_PROJECT_ROOT" \\
    --index "$FAKE_PROJECT_ROOT/data/models.release.json" "$@"
fi
exit 0
"""
GH_WRAPPER = """#!/bin/sh
pattern=""
directory=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --dir) directory="$2"; shift 2 ;;
    --pattern) pattern="$2"; shift 2 ;;
    *) shift ;;
  esac
done
printf '%s\\n' "$pattern" >> "$FAKE_GH_LOG"
if [ ! -f "$FAKE_GH_SOURCES/$pattern" ]; then
  echo "not uploaded" >&2
  exit 1
fi
mkdir -p "$directory"
cp "$FAKE_GH_SOURCES/$pattern" "$directory/$pattern"
exit 0
"""


@dataclass(frozen=True)
class FakeSetup:
    root: Path
    sources: Path
    gh_log: Path
    call_log: Path
    environment: dict[str, str]


def _write_pack(folder: Path, name: str) -> dict[str, object]:
    folder.mkdir(parents=True, exist_ok=True)
    content = f"weights of {name}".encode()
    temporary = folder / f".{name}.tar.xz"
    with tarfile.open(temporary, "w:xz", format=tarfile.PAX_FORMAT) as tar:
        entry = tarfile.TarInfo("weights.bin")
        entry.size = len(content)
        tar.addfile(entry, io.BytesIO(content))
    checksum = hashlib.sha256(temporary.read_bytes()).hexdigest()
    archive = temporary.with_name(f"{name}-{checksum[:8]}.tar.xz")
    temporary.replace(archive)
    return {
        "id": f"models/{name}", "kind": "archive", "url": f"{BASE}/{archive.name}",
        "sha256": checksum, "bytes": archive.stat().st_size, "unpack_to": f"models/{name}",
        "required": True, "title": {"en": name, "es": name},
    }


def _write_index(root: Path, items: list[dict[str, object]]) -> None:
    index = root / "data" / "models.release.json"
    index.parent.mkdir(parents=True, exist_ok=True)
    index.write_text(json.dumps({"tag": TAG, "items": items}), encoding="utf-8")


def _write_local_model(parent: Path, name: str, content: bytes, filename: str = "weights.bin") -> Path:
    folder = parent / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / filename).write_bytes(content)
    return folder


def _write_executable(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)


def _make_setup(tmp_path: Path, items: list[dict[str, object]] | None) -> FakeSetup:
    root = tmp_path / "project"
    script = root / "tools" / "scripts" / "setup_models.sh"
    script.parent.mkdir(parents=True)
    shutil.copyfile(SETUP_SCRIPT, script)
    if items is not None:
        _write_index(root, items)
    sources = tmp_path / "sources"
    sources.mkdir()
    gh_log, call_log = tmp_path / "gh.log", tmp_path / "python.log"
    _write_executable(root / ".venv" / "bin" / "python", PYTHON_WRAPPER)
    _write_executable(tmp_path / "bin" / "gh", GH_WRAPPER)

    environment = os.environ.copy()
    environment.update({
        "PATH": f"{tmp_path / 'bin'}:{environment.get('PATH', '')}",
        "FAKE_REAL_PYTHON": sys.executable, "FAKE_INSTALLER": str(INSTALLER),
        "FAKE_PROJECT_ROOT": str(root), "FAKE_GH_SOURCES": str(sources),
        "FAKE_GH_LOG": str(gh_log), "FAKE_CALL_LOG": str(call_log),
    })

    return FakeSetup(root, sources, gh_log, call_log, environment)


def _run_setup(setup: FakeSetup) -> subprocess.CompletedProcess[str]:
    script = setup.root / "tools" / "scripts" / "setup_models.sh"
    return subprocess.run(["/bin/sh", str(script)], cwd=setup.root, env=setup.environment,
                          capture_output=True, text=True, check=False)


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


@pytest.mark.parametrize("with_index", [True, False])
def test_setup_models_keeps_complete_local_packs_without_downloading(
        tmp_path: Path, with_index: bool) -> None:
    setup = _make_setup(tmp_path, None)
    if with_index:
        _write_index(setup.root, [_write_pack(setup.sources, name) for name in PACKS])
    files = {"selector": "model.safetensors", "prefilter": "weights.npz", "stt": "model.safetensors"}
    for name, filename in files.items():
        _write_local_model(setup.root / "models", name, f"local {name}".encode(), filename)

    result = _run_setup(setup)

    assert result.returncode == 0 and _lines(setup.gh_log) == []
    for name, filename in files.items():
        assert (setup.root / "models" / name / filename).read_bytes() == f"local {name}".encode()
    if with_index:
        assert "present   models/selector" in result.stdout and "no model packs to install" in result.stdout
        assert _lines(setup.call_log) == ["tools/packaging/install_models.py --download", PUBLIC_MODELS]
    else:
        assert _lines(setup.call_log) == [PUBLIC_MODELS]


def test_setup_models_downloads_packs_when_model_folders_are_empty(tmp_path: Path) -> None:
    setup = _make_setup(tmp_path, None)
    _write_index(setup.root, [_write_pack(setup.sources, name) for name in PACKS])
    _write_local_model(setup.root / "models", "selector", b"local selector")
    (setup.root / "models" / "prefilter").mkdir(parents=True)
    (setup.root / "models" / "stt").mkdir(parents=True)

    result = _run_setup(setup)

    assert result.returncode == 0
    assert (setup.root / "models" / "selector" / "weights.bin").read_bytes() == b"local selector"
    assert (setup.root / "models" / "prefilter" / "weights.bin").read_bytes() == b"weights of prefilter"
    assert (setup.root / "models" / "stt" / "weights.bin").read_bytes() == b"weights of stt"
    patterns = _lines(setup.gh_log)
    assert len(patterns) == 2 and sorted(p.split("-", 1)[0] for p in patterns) == ["prefilter", "stt"]
    assert _lines(setup.call_log) == ["tools/packaging/install_models.py --download", PUBLIC_MODELS]


@pytest.mark.parametrize("link_target", ["pack", "models"])
def test_setup_models_rejects_symlinked_model_directories(tmp_path: Path, link_target: str) -> None:
    setup = _make_setup(tmp_path, None)
    _write_index(setup.root, [_write_pack(setup.sources, name) for name in PACKS])
    outside = tmp_path / "outside"
    for name in PACKS:
        _write_local_model(outside, name, b"outside weights")
    if link_target == "models":
        os.symlink(outside, setup.root / "models")
    else:
        models = setup.root / "models"
        models.mkdir()
        os.symlink(outside / "selector", models / "selector")
        for name in PACKS[1:]:
            _write_local_model(models, name, b"local weights")

    result = _run_setup(setup)

    assert result.returncode != 0 and "symbolic link" in result.stderr
    assert (outside / "selector" / "weights.bin").read_bytes() == b"outside weights"
    assert _lines(setup.gh_log) == []
    assert _lines(setup.call_log) == []


def test_setup_models_rejects_nested_symlinks_without_touching_anything(tmp_path: Path) -> None:
    setup = _make_setup(tmp_path, None)
    _write_index(setup.root, [_write_pack(setup.sources, name) for name in PACKS])
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"outside weights")
    folder = _write_local_model(setup.root / "models", "selector", b"local selector")
    nested = folder / "nested"
    nested.mkdir()
    os.symlink(outside, nested / "weights.bin")
    for name in PACKS[1:]:
        _write_local_model(setup.root / "models", name, f"local {name}".encode())

    result = _run_setup(setup)

    assert result.returncode != 0 and "symbolic link" in result.stderr
    assert outside.read_bytes() == b"outside weights"
    assert (folder / "weights.bin").read_bytes() == b"local selector"
    assert _lines(setup.gh_log) == [] and _lines(setup.call_log) == []


@pytest.mark.parametrize("contents", [
    {"config.json": b"{}"},
    {"config.json": b"{}\n", "model.safetensors.part": b"partial"},
    {"model.safetensors": b""},
])
def test_setup_models_errors_on_metadata_only_or_partial_packs(
        tmp_path: Path, contents: dict[str, bytes]) -> None:
    setup = _make_setup(tmp_path, None)
    _write_index(setup.root, [_write_pack(setup.sources, name) for name in PACKS])
    folder = setup.root / "models" / "selector"
    folder.mkdir(parents=True)
    for filename, content in contents.items():
        (folder / filename).write_bytes(content)
    for name in PACKS[1:]:
        _write_local_model(setup.root / "models", name, f"local {name}".encode())

    result = _run_setup(setup)

    assert result.returncode != 0
    assert "metadata-only" in result.stderr or "partial" in result.stderr
    assert sorted(os.listdir(folder)) == sorted(contents)
    for filename, content in contents.items():
        assert (folder / filename).read_bytes() == content
    assert _lines(setup.gh_log) == [] and _lines(setup.call_log) == []


def test_setup_models_says_the_packs_are_not_published_and_goes_on_to_the_public_ones(tmp_path: Path) -> None:
    setup = _make_setup(tmp_path, None)

    result = _run_setup(setup)

    assert result.returncode == 0 and "not published yet" in result.stderr
    assert "data/models.release.json" in result.stderr and "documentation/SETUP.md" in result.stderr
    assert not (setup.root / "models").exists()
    assert _lines(setup.gh_log) == []
    assert _lines(setup.call_log) == [PUBLIC_MODELS]


def test_the_public_models_start_with_speech_and_skip_the_languages_without_one_of_their_own() -> None:
    names = publicmodels.names()

    assert names[0] == transcription.config()["multilingual"]["model"]
    assert len(names) == len(set(names)) and all("/" in name for name in names)
