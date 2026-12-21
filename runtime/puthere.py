from __future__ import annotations

from typing import TYPE_CHECKING

from .result import DONE

if TYPE_CHECKING:
    from .session_types import Report
    from .snapshot import Snapshot

WRITE_VERBS = frozenset(("type", "paste", "save"))
CORRECTIVE = ("The request asked to put the result in {place}, and nothing was written there yet: "
              "go there and write it before answering.")
UNKNOWN_PLACE = "the place the request names"


def destination_app(origin: Snapshot | None) -> str:
    """The app the request started in, or "" when it is unknown or private (name withheld)."""
    from .draftprivacy import is_private_snapshot

    if origin is None or is_private_snapshot(origin):
        return ""

    return str((origin.app or {}).get("name") or "")


def asks_to_put_somewhere(report: Report) -> bool:
    """Whether the request asked to write, paste or put something in a place."""
    from .routing import writes_in_a_place

    return writes_in_a_place(report.transcript, report.lang)


def wrote_in_the_destination(report: Report, origin: Snapshot | None) -> bool:
    """Whether a typing, pasting or saving line ran in front of the app the request asked for.

    With no known destination any successful write counts: the request was answered with the
    result, and a place to check against is what is missing.
    """
    app = destination_app(origin)

    return any(_is_write_in(action, app) for action in report.actions)


def corrective_line(origin: Snapshot | None) -> str:
    """The one line that tells the planner what the request still owes, in plain fixed English."""
    return CORRECTIVE.format(place=destination_app(origin) or UNKNOWN_PLACE)


def _is_write_in(action: dict, app: str) -> bool:
    if action.get("status") != DONE or _verb(action) not in WRITE_VERBS:
        return False

    return not app or str(action.get("app") or "") == app


def _verb(action: dict) -> str:
    return str(action.get("line") or "").split(" ", 1)[0]
