from __future__ import annotations

import math
from collections.abc import Hashable, Iterable

from vendor.opendive.mac import tree as T

from . import moments
from .controls import NUMBER_ROLES, number_text
from .listitems import CHOOSES

RANGE_SEPARATOR = ".."


def note_state(node: dict, raw: dict, announced: set[object]) -> None:
    """Keep what the plain walk drops of a control: the selection its container announced and the date it holds.

    Args:
        node: The neutral node being read.
        raw: The attributes read for it.
        announced: Handles containers named so far, extended with this node's own.
    """
    mark_announced_selection(node, raw, announced)

    if moment := moments.shown(raw.get("AXValue")):
        node["value"] = moment


def mark_announced_selection(node: dict, raw: dict, announced: set[object]) -> None:
    """Mark a node the selection its container announced, and add what it announces in turn.

    A tab group, a radio group or a list says which of its children is chosen through
    AXSelectedChildren rather than a flag on the child; a node is marked here once its handle is
    one of those. Children are visited after their container, so what a container announces is
    seen when each of its children is marked. A node whose handle was not kept is left alone.

    Args:
        node: The neutral node being read.
        raw: The attributes read for it.
        announced: Handles containers named so far, extended with this node's own.
    """
    handle = node.get(T.HANDLE)
    if handle is None:
        return

    if isinstance(handle, Hashable) and handle in announced:
        node["selected"] = True

    selected = raw.get("AXSelectedChildren")
    if isinstance(selected, Iterable) and not isinstance(selected, (str, bytes, dict)):
        node[CHOOSES] = True
        announced.update(child for child in selected if child is not None and isinstance(child, Hashable))


def value_range(role: str, minimum: object, maximum: object) -> str:
    """The numeric range a slider or a stepper moves in, as "low..high"; "" when it has none.

    Args:
        role: The node's AX role.
        minimum: The AXMinValue the control reported, if any.
        maximum: The AXMaxValue the control reported, if any.
    """
    if role not in NUMBER_ROLES:
        return ""

    low, high = _number(minimum), _number(maximum)
    if low is None or high is None or low >= high:
        return ""

    return f"{number_text(low)}{RANGE_SEPARATOR}{number_text(high)}"


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None
