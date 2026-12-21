from __future__ import annotations

import os
import shutil

NAME = "freefall-benchmark-sandbox"
SEED_FILES = ("alpha.txt", "beta.txt", "gamma.txt")


def sandbox_folder(home: str | None = None) -> str:
    """The harness's own scratch folder, directly in the user's home folder."""
    return os.path.join(home or os.path.expanduser("~"), NAME)


SANDBOX = sandbox_folder()


def create_sandbox(home: str | None = None) -> str:
    """Empty the scratch folder, create it fresh and seed the files a Finder task expects."""
    folder = sandbox_folder(home)
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    for name in SEED_FILES:
        open(os.path.join(folder, name), "w").close()
    return folder


def remove_sandbox(home: str | None = None) -> None:
    """Remove the scratch folder, leaving nothing of the run behind."""
    shutil.rmtree(sandbox_folder(home), ignore_errors=True)
