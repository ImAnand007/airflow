from __future__ import annotations

import os
import subprocess
import tempfile
from collections.abc import Callable

from tools.packaging.windows.errors import SUBPROCESS_ERRORS

EXPORT_FILTERS = ("--frozen", "--no-dev", "--no-emit-project", "--group", "full")
EXPORT_OPTIONS = ("--no-header", "--no-annotate", "--format", "requirements-txt")
INSTALL_PLATFORM = "x86_64-pc-windows-msvc"
TARGET_PYTHON_VERSION = "3.12"
INSTALL_FLAGS = (
    "--require-hashes",
    "--no-deps",
    "--python-platform",
    INSTALL_PLATFORM,
    "--python-version",
    TARGET_PYTHON_VERSION,
    "--only-binary",
    ":all:",
)
REQUIREMENTS_FILE = "windows-requirements.txt"
EXPORT_FAILED = "the requirements could not be exported"
INSTALL_FAILED = "the packages could not be installed"


def export_requirements(root: str,
                        run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> str:
    """The frozen hashed production requirements, including the full group, for Windows.

    Args:
        root: Repository root holding `uv.lock`.
        run: Process launcher, replaced by a fake in tests.

    Returns:
        The requirements text from `uv export`.

    Raises:
        RuntimeError: `uv export` failed or could not be launched.
    """
    command = ["uv", "export", *EXPORT_FILTERS, *EXPORT_OPTIONS]

    try:
        completed = run(command, capture_output=True, text=True, cwd=root)
    except SUBPROCESS_ERRORS as error:
        raise RuntimeError(EXPORT_FAILED) from error

    if completed.returncode != 0:
        raise RuntimeError(EXPORT_FAILED)

    return completed.stdout


def install_packages(root: str, site_packages: str,
                     run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> None:
    """Install the frozen hashed requirements as Windows CPU wheels.

    Args:
        root: Repository root holding `uv.lock`.
        site_packages: The staged `Lib/site-packages` folder.
        run: Process launcher, replaced by a fake in tests.

    Raises:
        RuntimeError: `uv pip install` failed or could not be launched.
    """
    requirements = export_requirements(root, run=run)

    with tempfile.TemporaryDirectory(prefix="freefall-windows-") as folder:
        request = os.path.join(folder, REQUIREMENTS_FILE)
        with open(request, "w", encoding="utf-8") as file:
            file.write(requirements)

        command = ["uv", "pip", "install", "--target", site_packages, *INSTALL_FLAGS, "-r", request]

        try:
            completed = run(command, capture_output=True, text=True)
        except SUBPROCESS_ERRORS as error:
            raise RuntimeError(INSTALL_FAILED) from error

    if completed.returncode != 0:
        raise RuntimeError(INSTALL_FAILED)
