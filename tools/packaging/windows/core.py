from __future__ import annotations

import os
import shutil

from tools.packaging.windows.layout import RELEASE_FILES, VERSION_FILE

CODE_FOLDERS = ("runtime", "action", "transcription", "desktop", "vendor")
DATA_FOLDERS = ("lang", "prompts")
DATA_FILE_SUFFIXES = (".yaml", ".json")
IGNORE_PATTERNS = ("__pycache__", "*.pyc", "*.pyo", ".DS_Store")


def copy_code(root: str, core: str) -> None:
    """The project's packages, each folder whole, at the root of the core."""
    ignore = shutil.ignore_patterns(*IGNORE_PATTERNS)

    for name in CODE_FOLDERS:
        shutil.copytree(os.path.join(root, name), os.path.join(core, name), ignore=ignore)


def copy_data(root: str, core: str) -> None:
    """The data the core reads at run time, by the allow-list: no recording, no screen, no eval set."""
    destination = os.path.join(core, "data")
    os.makedirs(destination)

    for entry in sorted(os.listdir(os.path.join(root, "data"))):
        source = os.path.join(root, "data", entry)
        if os.path.isdir(source) and entry in DATA_FOLDERS:
            shutil.copytree(source, os.path.join(destination, entry))
        elif os.path.isfile(source) and entry.endswith(DATA_FILE_SUFFIXES) and not entry.startswith("."):
            shutil.copy2(source, os.path.join(destination, entry))


def write_version(core: str, release: str) -> None:
    """`core/VERSION` carries the release string every other piece reads."""
    with open(os.path.join(core, VERSION_FILE), "w", encoding="utf-8") as file:
        file.write(release + "\n")


def copy_release_files(root: str, payload: str) -> None:
    """The project's LICENSE and NOTICE, at the root of the payload."""
    for name in RELEASE_FILES:
        shutil.copy2(os.path.join(root, name), os.path.join(payload, name))


def stage_core(root: str, core: str, release: str) -> None:
    """The core's packages, its data and its version, into an empty `core`."""
    os.makedirs(core)
    copy_code(root, core)
    copy_data(root, core)
    write_version(core, release)
