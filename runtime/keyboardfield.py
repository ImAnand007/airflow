from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import TYPE_CHECKING

from . import controls
from .ground import is_frame
from .snapshot import VALUE_LIMIT, Element

if TYPE_CHECKING:
    from .livecontrol import Accessibility

NAMES = ["AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXPlaceholderValue", "AXEnabled", "AXFrame", "AXValue"]


def unlisted(accessibility: Accessibility, handle: object | None, elements: Sequence[Element],
             secure_subroles: Collection[str]) -> list[Element]:
    """The text field that has the keyboard, when the walk of the window missed it.

    An editor that opens over a row or a cell often hangs outside the tree the window lists.
    """
    raw = _attributes(accessibility, handle) if handle is not None else {}
    role, subrole = str(raw.get("AXRole") or ""), str(raw.get("AXSubrole") or "")
    if role not in controls.TEXT_ROLES:
        return []

    holder = next((element for element in elements if element.focused), None)
    for element in elements:
        element.focused = False
    is_secure = subrole in secure_subroles
    names = (raw.get(name) for name in ("AXTitle", "AXDescription", "AXPlaceholderValue"))
    value, frame = raw.get("AXValue"), raw.get("AXFrame")

    return [Element(
        id=len(elements) + 1, role=role, subrole=subrole, handle=handle, focused=True, secure=is_secure,
        kind="securefield" if is_secure else controls.short_kind(role, subrole) or "textfield",
        label=next((name.strip() for name in names if isinstance(name, str) and name.strip()), ""),
        value=value[:VALUE_LIMIT] if isinstance(value, str) and not is_secure else "",
        enabled=controls.reports_enabled(raw.get("AXEnabled")), frame=list(frame) if is_frame(frame) else None,
        in_web=holder.in_web if holder else any(element.in_web for element in elements),
        region=holder.region if holder else "")]


def _attributes(accessibility: Accessibility, handle: object) -> dict[str, object]:
    try:
        return accessibility.attrs(handle, NAMES) or {}
    except Exception:  # noqa: BLE001  a vanished field takes no text
        return {}
