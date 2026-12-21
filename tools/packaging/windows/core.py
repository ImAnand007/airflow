from __future__ import annotations

import os
import shutil

from tools.packaging.build_core import copy_code, copy_data, write_version
from tools.packaging.windows.layout import RELEASE_FILES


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
