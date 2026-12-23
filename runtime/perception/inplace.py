from __future__ import annotations

from collections.abc import Callable

from vendor.opendive.mac import tree

from .. import axtree, controlaction, controls, hitcheck, livecontrol, pointrules
from ..actions import Action
from ..consent import selected_rows
from ..safety import classify, is_erase
from ..snapshot import Element, Snapshot
from .repaint import Repaint

HELD_ATTRIBUTE_NAMES = ["AXValue", "AXSelected"]
NAMED_VERBS = frozenset({"press", "open", "menu", "focus", "type"})
KEYBOARD_VERBS = frozenset({"key", "type"})

PlaceCheck = Callable[[Action, Snapshot], bool]


def place_check(reader: object) -> PlaceCheck:
    """How a caller without a reader asks whether what a line acts on is, right now, as a read just taken has it.

    It asks the app for the window, the document and that one control, not for the whole window. What it cannot tell
    is not in place, and a line with a risk is never judged by it, since what is around the control may matter then.
    """
    def is_in_place(action: Action, snapshot: Snapshot) -> bool:
        accessibility, pid = getattr(reader, "ax", None), snapshot.app.get("pid")
        if accessibility is None or not pid or snapshot.binding is None or snapshot.context_menu:
            return False
        if is_erase(action) or classify(action, snapshot) is not None:
            return False
        if not snapshot.binding.matches(accessibility, pid):
            return False
        if action.target is None:
            return action.verb in KEYBOARD_VERBS and _has_same_keyboard(accessibility, snapshot)

        return action.verb in NAMED_VERBS and _is_same_control(reader, snapshot.get(action.target), snapshot)

    return is_in_place


def live_repaint(reader: object, read_point: pointrules.ReadPoint | None, has_come: Callable[[], bool]) -> Repaint:
    """The checks of a line that ask the app itself, over one reader."""
    return Repaint(hitcheck.center_check(reader), hitcheck.point_check(reader, read_point), has_come,
                   place_check(reader))


def _is_same_control(reader: object, element: Element | None, snapshot: Snapshot) -> bool:
    """Whether a control has the name, the state and the frame of the read, and nothing covers its middle."""
    if element is None or element.handle is None or element.offscreen or element.secure:
        return False

    attributes = livecontrol.control_attributes(reader.ax, element)
    if not controls.reports_enabled(attributes.get("AXEnabled")):
        return False
    if not livecontrol.still_same(reader.ax, element, attributes) or not _holds_the_same(reader.ax, element):
        return False
    if not hitcheck.same_frame(element.frame, hitcheck.live_frame(reader, element)):
        return False

    return hitcheck.center_check(reader)(element, snapshot)


def _has_same_keyboard(accessibility: livecontrol.Accessibility, snapshot: Snapshot) -> bool:
    """Whether the keyboard is where the read has it, on what holds the same, with no rows selected to act on."""
    if selected_rows(snapshot):
        return False
    if not controlaction.is_focused_as_read(snapshot.elements, accessibility, snapshot.app["pid"]):
        return False

    return all(_holds_the_same(accessibility, element) for element in snapshot.elements if element.focused)


def _holds_the_same(accessibility: livecontrol.Accessibility, element: Element) -> bool:
    if element.secure:
        return False
    attributes = livecontrol.live_attrs(accessibility, element.handle, HELD_ATTRIBUTE_NAMES)
    if not attributes:
        return False

    node = {"value": tree.scalar(attributes.get("AXValue")), "in_web": element.in_web}
    value, _ = axtree.shown_value(node, element.role, element.secure)
    is_chosen = element.role in controls.SELECTABLE_ROLES and controls.reports_selected(attributes.get("AXSelected"))
    is_selected = is_chosen or controls.is_on(element.role, node["value"])

    return value == element.value and is_selected == element.selected
