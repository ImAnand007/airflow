from __future__ import annotations

from typing import TYPE_CHECKING

from .result import DONE

if TYPE_CHECKING:
    from .session_types import Report

WRITE_VERBS = frozenset(("type", "paste", "save"))
CORRECTIVE = ("The request asked to put the result in the place it names, and nothing was written there "
              "yet: go there and write it before answering.")


def asks_to_put_somewhere(report: Report) -> bool:
    """Whether the request asked to write, paste or put something in a place."""
    from .routing import writes_in_a_place

    return writes_in_a_place(report.transcript, report.lang)


def wrote_something(report: Report) -> bool:
    """Whether any successful typing, pasting or saving line ran: the request was written somewhere."""
    return any(_is_write(action) for action in report.actions)


def _is_write(action: dict) -> bool:
    return action.get("status") == DONE and str(action.get("verb") or "") in WRITE_VERBS
