from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path

VERSION_FILE = "VERSION"
PROJECT_FILE = "pyproject.toml"
UNKNOWN_VERSION = "unknown"
VERSION_PATTERN = re.compile(
    r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
    r"(?:-[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?"
    r"(?:\+[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?"
)
ROOT = Path(__file__).resolve().parent.parent


def read_version(root: str | os.PathLike[str] = ROOT) -> str:
    """Read the core version from installed metadata or the project file.

    Args:
        root: Folder holding `VERSION` or `pyproject.toml` beside the packages.

    Returns:
        The validated version, or `UNKNOWN_VERSION` when no valid source exists.
    """
    source = Path(root)
    installed_file = source / VERSION_FILE
    if installed_file.is_file():
        return _read_installed_version(installed_file)

    project_file = source / PROJECT_FILE
    if project_file.is_file():
        return _read_project_version(project_file)

    return UNKNOWN_VERSION


def _read_installed_version(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return UNKNOWN_VERSION

    return _validated_version(text)


def _read_project_version(path: Path) -> str:
    try:
        with path.open("rb") as file:
            document = tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return UNKNOWN_VERSION

    project = document.get("project")
    if not isinstance(project, dict):
        return UNKNOWN_VERSION

    return _validated_version(project.get("version"))


def _validated_version(candidate: object) -> str:
    if not isinstance(candidate, str):
        return UNKNOWN_VERSION

    text = candidate.strip()
    if VERSION_PATTERN.fullmatch(text) is None:
        return UNKNOWN_VERSION

    return text


CORE_VERSION = read_version()
