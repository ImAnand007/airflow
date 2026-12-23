from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..files.words import VERBS as FILE_VERBS
from ..judge.schema import Evidence
from ..snapshot import quote_field

if TYPE_CHECKING:
    from ..look import Picture
    from ..session_types import Report
    from ..snapshot import Snapshot

RECENT_ACTIONS = 20
RECENT_EFFECTS = 8          # the text sent is cut at a length, and the screen comes last


@dataclass(frozen=True)
class EvidenceRequest:
    report: Report
    snapshot: Snapshot | None = None
    picture: Picture | None = None


def evidence_for(request: EvidenceRequest) -> Evidence:
    """The task, what the recent action lines did, the screen as text and its picture when there is one.

    What the planner says of its own work is left out: only what was read on the Mac is evidence.
    """
    from ..planner import screen_text

    actions = request.report.actions[-RECENT_ACTIONS:]
    executed = [*map(_named, actions[:-RECENT_EFFECTS]), *map(_describe, actions[-RECENT_EFFECTS:])]
    text = "\n".join([
        f"Task: {request.report.transcript}",
        "Recent actions:",
        "\n".join(executed) or "(nothing yet)",
        "Screen:",
        screen_text(request.snapshot, private=False, values=True),
    ])

    return Evidence(text=text, picture=request.picture.data_url if request.picture is not None else None)


def _describe(action: dict) -> str:
    """What one recorded action did: the element it acted on and what it changed, when the report has them."""
    effect = str(action.get("effect") or "")

    return _named(action) + (f"; {effect}" if effect else "")


def _named(action: dict) -> str:
    described = f'{action.get("line", "")} -> {action.get("status", "")}'
    if action.get("verb") in FILE_VERBS and action.get("detail"):
        return f'{described}: {action["detail"]}'     # read from the disk: no screen shows it

    label = " ".join(str(action.get("label") or "").split())
    kind = str(action.get("kind") or "").strip()
    if not label or not kind:
        return described

    return f'{described} ({kind} "{quote_field(label)}")'
