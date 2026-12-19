from __future__ import annotations

import importlib.util
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

from runtime import server, version

REPOSITORY = Path(__file__).resolve().parent.parent.parent


def read_project_version() -> str:
    with (REPOSITORY / "pyproject.toml").open("rb") as file:
        return str(tomllib.load(file)["project"]["version"])


def load_build_app() -> ModuleType:
    path = REPOSITORY / "tools" / "packaging" / "build_app.py"
    spec = importlib.util.spec_from_file_location("build_app", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_the_repository_version_comes_from_pyproject() -> None:
    expected = read_project_version()

    assert version.read_version(REPOSITORY) == expected
    assert version.CORE_VERSION == expected
    assert server.CORE_VERSION == expected
    assert load_build_app().VERSION == expected


def test_the_installed_core_reads_its_version_file(tmp_path: Path) -> None:
    write(tmp_path / version.VERSION_FILE, "0.2.0\n")

    assert version.read_version(tmp_path) == "0.2.0"


def test_a_prerelease_installed_version_is_preserved(tmp_path: Path) -> None:
    write(tmp_path / version.VERSION_FILE, "0.2.0-rc.1\n")

    assert version.read_version(tmp_path) == "0.2.0-rc.1"


def test_the_installed_version_wins_over_project_metadata(tmp_path: Path) -> None:
    write(tmp_path / version.VERSION_FILE, "0.2.1\n")
    write(tmp_path / version.PROJECT_FILE, '[project]\nversion = "9.9.9"\n')

    assert version.read_version(tmp_path) == "0.2.1"


def test_a_missing_version_source_fails_closed(tmp_path: Path) -> None:
    assert version.read_version(tmp_path) == version.UNKNOWN_VERSION


def test_a_legacy_app_without_metadata_fails_closed(tmp_path: Path) -> None:
    write(tmp_path / "runtime" / "__init__.py", "")

    assert version.read_version(tmp_path) == version.UNKNOWN_VERSION


def test_a_malformed_installed_version_does_not_fall_back_to_project_metadata(tmp_path: Path) -> None:
    write(tmp_path / version.VERSION_FILE, "not a version\n")
    write(tmp_path / version.PROJECT_FILE, '[project]\nversion = "9.9.9"\n')

    assert version.read_version(tmp_path) == version.UNKNOWN_VERSION


def test_environment_variables_do_not_override_the_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FREEFALL_VERSION", "9.9.9")

    assert version.read_version(tmp_path) == version.UNKNOWN_VERSION


@pytest.mark.parametrize(
    "text",
    [
        "[tool]\nname = 'freefall'\n",
        "[project]\nname = 'freefall'\n",
        "[project]\nversion = 2\n",
        "[project]\nversion = 'latest'\n",
        '[project]\nversion = "0.2.0\\nextra"\n',
        "[project]\nversion = ",
    ],
)
def test_malformed_project_metadata_fails_closed(tmp_path: Path, text: str) -> None:
    write(tmp_path / version.PROJECT_FILE, text)

    assert version.read_version(tmp_path) == version.UNKNOWN_VERSION
