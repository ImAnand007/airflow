from __future__ import annotations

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
