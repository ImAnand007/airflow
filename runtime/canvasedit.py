from __future__ import annotations

from typing import TYPE_CHECKING

from . import drawing, lang, target
from .actions import Action
from .live_types import LiveReport
from .result import DONE
from .snapshot import Snapshot

if TYPE_CHECKING:
    from .live import LiveCommand


def _keys(text: str, code: str) -> tuple[str, ...]:
    vocabulary = lang.load(code).fast.get("drawing_edit")
    if not vocabulary:
        return ()
    words = lang.fold(text.strip().rstrip(".!")).split()
    if not words or words[0] not in vocabulary["verbs"]:
        return ()

    subject = " ".join(words[1:])
    if subject in vocabulary["whole"]:
        return "cmd+a", "delete"
    if subject in vocabulary["selection"]:
        return ("delete",)
    return ()


def current(reader, snapshot: Snapshot) -> drawing.Destination | None:
    """Read the actual keyboard owner independently of the projected accessibility tree."""
    front = target.actual_front(reader)
    if not front or not front.get("pid") or front.get("pid") != snapshot.app.get("pid"):
        return None
    try:
        application = reader.ax.app_element(front["pid"])
        focus = reader.ax.attr_raw(application, "AXFocusedUIElement")
    except (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError):
        return None

    return drawing.destination(snapshot, focus)


def perform(command: LiveCommand, report: LiveReport, raw: str) -> str:
    """Consume only a complete explicit request, never a plan, transcript fragment or replay."""
    if raw != report.transcript or command.fired or command.halted or command.ex.dry_run:
        return ""
    keys = _keys(raw, report.lang)
    if not keys:
        return ""

    messages = lang.load(report.lang).fast["drawing_edit"]
    snapshot = command._read_fresh()
    destination = current(command.session.reader, snapshot)
    if not destination:
        return messages["unavailable"]

    for key in keys:
        if key == "delete":
            snapshot = command._read_fresh()
        if current(command.session.reader, snapshot) != destination or command.ex.stop.is_set():
            return messages["changed"]

        action = Action("key", text=key)
        outcome = command.ex.run(action, snapshot, report.lang, drawing_edit=destination)
        report.actions.append({"line": outcome.action, "status": outcome.status, "detail": outcome.detail,
                               "source": "fast", "risk": outcome.risk})
        command.notify("action", line="key", status=outcome.status, app=outcome.app or None)
        if outcome.status != DONE:
            return messages["changed"]

    return messages["sent"]
