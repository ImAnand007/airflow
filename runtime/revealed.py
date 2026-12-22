from __future__ import annotations

from dataclasses import replace

from . import ground, strictness
from .actions import Action
from .pointfresh import PointLine, control_at, is_same_frame
from .revision import is_same_window
from .safety import classify
from .snapshot import Element, Snapshot
from .surface import pictured_frame

CLICKS = frozenset({"press", "open", "menu"})


def find_revealed(line: PointLine) -> Action | None:
    """A click on a point of the page behind a dialog that the step before it closed, on the control that is there.

    The picture shows the page dimmed and the read lists nothing of it, so the click is only kept on a control with no
    risk that an earlier read of this task had at the same place, under the same name.

    Args:
        line: The line, the read and picture it was planned on, the fresh read and the reads before it.

    Returns:
        The line on that control, or None when what is at the point is not known.
    """
    action, planned, fresh = line.action, line.planned, line.fresh
    if strictness.is_strict() or action.verb not in CLICKS or action.start is None or line.picture is None:
        return None
    if planned is None or not is_same_window(planned, fresh):
        return None

    place = ground.relative(pictured_frame(planned, line.picture), action.start)
    control = control_at(fresh, place.point) if place.is_grounded else None
    if control is None or control_at(planned, place.point) is not None:
        return None
    if not any(is_same_window(earlier, fresh) and _had(earlier, control) for earlier in line.earlier):
        return None

    click = replace(action, target=control.id, start=None)

    return click if classify(click, fresh) is None else None


def _had(earlier: Snapshot, control: Element) -> bool:
    """Whether a read had a control with the same name in the same place."""
    return any((other.role, other.kind, other.label, other.href) == (control.role, control.kind, control.label, control.href)
               and is_same_frame(other.frame, control.frame) for other in earlier.elements)
