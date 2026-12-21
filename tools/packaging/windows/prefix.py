from __future__ import annotations

import os
import shutil

from tools.packaging.windows.layout import INTERPRETER_NAME, NATIVE_LIBRARY_NAME
from tools.packaging.windows.links import copy_tree_without_links, is_link_or_reparse_point

BUILD_MARKER = "BUILD"
PYTHON_LIBRARY = "python312.dll"
VENV_MARKER = "pyvenv.cfg"


def managed_prefix(python_executable: str) -> str:
    """The prefix of a uv-managed standalone CPython 3.12, or raise ValueError.

    Args:
        python_executable: Absolute path of the `python.exe` to stage.

    Returns:
        The prefix folder that holds the interpreter.

    Raises:
        ValueError: The path is not an absolute uv-managed standalone `python.exe`.
    """
    if not os.path.isabs(python_executable):
        raise ValueError("--python must be an absolute path")
    if os.path.basename(python_executable).lower() != INTERPRETER_NAME:
        raise ValueError(f"--python must point at {INTERPRETER_NAME}")
    if not os.path.isfile(python_executable):
        raise ValueError(f"--python is not a file: {python_executable}")
    if is_link_or_reparse_point(python_executable):
        raise ValueError("--python must not be a symbolic link or reparse point")

    prefix = os.path.dirname(python_executable)
    if is_link_or_reparse_point(prefix):
        raise ValueError("--python must not live under a symbolic link or reparse point")

    _require_absent(prefix, VENV_MARKER)
    _require_marker(prefix, BUILD_MARKER)
    _require_marker(prefix, PYTHON_LIBRARY)
    return prefix


def _require_marker(prefix: str, name: str) -> None:
    marker = os.path.join(prefix, name)
    if not os.path.isfile(marker) or is_link_or_reparse_point(marker):
        raise ValueError(f"--python is not a uv-managed standalone CPython 3.12 prefix: no {name}")


def _require_absent(prefix: str, name: str) -> None:
    if os.path.exists(os.path.join(prefix, name)):
        raise ValueError(f"--python is a virtual environment, not a uv-managed standalone prefix: {name}")


def copy_prefix(prefix: str, destination: str) -> None:
    """Copy the interpreter prefix into `destination`, refusing links and reparse points.

    Raises:
        ValueError: The prefix holds a symbolic link or reparse point.
    """
    copy_tree_without_links(prefix, destination)


def place_native(native: str, destination: str) -> None:
    """Copy the native library beside the staged interpreter.

    Args:
        native: Absolute path of `freefall_native.dll`.
        destination: The staged `python` folder.

    Raises:
        ValueError: The native library is not an absolute non-empty `freefall_native.dll`.
    """
    if not os.path.isabs(native):
        raise ValueError("--native must be an absolute path")
    if os.path.basename(native).lower() != NATIVE_LIBRARY_NAME:
        raise ValueError(f"--native must point at {NATIVE_LIBRARY_NAME}")
    if not os.path.isfile(native) or os.path.getsize(native) == 0:
        raise ValueError(f"--native is not a non-empty file: {native}")
    if is_link_or_reparse_point(native):
        raise ValueError("--native must not be a symbolic link or reparse point")

    shutil.copy2(native, os.path.join(destination, NATIVE_LIBRARY_NAME))
