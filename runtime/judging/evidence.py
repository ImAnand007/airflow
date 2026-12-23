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


@dataclass(frozen=True)
class EvidenceRequest:
    report: Report
    snapshot: Snapshot | None = None
    picture: Picture | None = None


def evidence_for(request: EvidenceRequest) -> Evidence:
    """The task, the recent action lines, the screen as text and its picture when there is one."""
    from ..planner import screen_text

    executed = [_describe(action) for action in request.report.actions[-RECENT_ACTIONS:]]
    text = "\n".join([
        f"Task: {request.report.transcript}",
        "Recent actions:",
        "\n".join(executed) or "(nothing yet)",
        "Screen:",
        screen_text(request.snapshot, private=False, values=True),
    ])

    return Evidence(text=text, picture=request.picture.data_url if request.picture is not None else None)


def _describe(action: dict) -> str:
    """What one recorded action did, naming the element it acted on when the report has it."""
    described = f'{action.get("line", "")} -> {action.get("status", "")}'
    if action.get("verb") in FILE_VERBS and action.get("detail"):
        return f'{described}: {action["detail"]}'     # read from the disk: no screen shows it

    label = " ".join(str(action.get("label") or "").split())
    kind = str(action.get("kind") or "").strip()
    if not label or not kind:
        return described

    return f'{described} ({kind} "{quote_field(label)}")'
