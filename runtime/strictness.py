from __future__ import annotations

import os

from . import environment


def is_strict() -> bool:
    """Whether text goes only to controls that say they are text fields, and paths only to folders of the person.

    Off as shipped: any place that holds the keyboard takes text, such as the cell of a spreadsheet in an app or a page.
    AIRFLOW_STRICT=1 or 0 decides it for one run, over data/fast.yaml: guards.strict.
    """
    chosen = environment.variable("STRICT")
    if chosen in ("0", "1"):
        return chosen == "1"

    from .fast import config

    return bool((config().get("guards") or {}).get("strict", False))


def path_refusal(path: str) -> str:
    """Why a path is not opened, or an empty text. A file that would run is never opened by its path."""
    home = os.path.realpath(os.path.expanduser("~"))
    is_folder = os.path.isdir(path) and not path.endswith(".app")
    if not is_strict():
        is_document = os.path.isfile(path) and not os.access(path, os.X_OK)
        return "" if is_folder or is_document else "no folder or document at that path"
    if not is_folder:
        return "not a folder"

    is_shown = path == home or path.startswith(home + os.sep) or path == "/Applications"
    return "" if is_shown else "only folders in the home folder, or /Applications"
