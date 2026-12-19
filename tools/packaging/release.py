from __future__ import annotations

import os
import tomllib

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PACKAGING = os.path.join(ROOT, "tools", "packaging")
PYPROJECT = os.path.join(ROOT, "pyproject.toml")
RUNTIME_EXCLUDES = ("torch",)


def release_version() -> str:
    """The one version the product carries, read from `pyproject.toml`."""
    with open(PYPROJECT, "rb") as file:
        return str(tomllib.load(file)["project"]["version"])
