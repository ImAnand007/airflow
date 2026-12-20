from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..judge.schema import Evidence

if TYPE_CHECKING:
    from ..look import Picture
    from ..session_types import Report
    from ..snapshot import Snapshot

RECENT_ACTIONS = 10


@dataclass(frozen=True)
class EvidenceRequest:
    report: Report
    snapshot: Snapshot | None = None
    picture: Picture | None = None


def evidence_for(request: EvidenceRequest) -> Evidence:
    """The task, the recent action lines, the screen as text and its picture when there is one."""
    from ..planner import screen_text

    executed = [f'{action.get("line", "")} -> {action.get("status", "")}'
                for action in request.report.actions[-RECENT_ACTIONS:]]
    text = "\n".join([
        f"Task: {request.report.transcript}",
        "Recent actions:",
        "\n".join(executed) or "(nothing yet)",
        "Screen:",
        screen_text(request.snapshot, private=False, values=True),
    ])

    return Evidence(text=text, picture=request.picture.data_url if request.picture is not None else None)
