from __future__ import annotations

import os

from tools.packaging.windows.links import is_link_or_reparse_point

PYTHON_FOLDER = "python"
CORE_FOLDER = "core"
INTERPRETER_NAME = "python.exe"
NATIVE_LIBRARY_NAME = "freefall_native.dll"
SITE_PACKAGES_FOLDERS = ("Lib", "site-packages")
VERSION_FILE = "VERSION"
RELEASE_FILES = ("LICENSE", "NOTICE")


def python_folder(payload: str) -> str:
    """The folder that holds the staged interpreter and the native library."""
    return os.path.join(payload, PYTHON_FOLDER)


def core_folder(payload: str) -> str:
    """The folder that holds the staged core's packages and data."""
    return os.path.join(payload, CORE_FOLDER)


def site_packages(payload: str) -> str:
    """The folder the frozen production dependencies are installed into."""
    return os.path.join(python_folder(payload), *SITE_PACKAGES_FOLDERS)


def require_empty_output(out: str) -> None:
    """Refuse an output path that is a link, a file or a non-empty folder.

    Raises:
        ValueError: The output path already holds something or is not a plain folder.
    """
    if not os.path.lexists(out):
        return

    if is_link_or_reparse_point(out):
        raise ValueError(f"the output folder must not be a symbolic link: {out}")
    if not os.path.isdir(out):
        raise ValueError(f"the output path is not a folder: {out}")
    if os.listdir(out):
        raise ValueError(f"the output folder is not empty: {out}")
