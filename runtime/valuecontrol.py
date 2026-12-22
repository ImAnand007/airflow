from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Protocol

from . import moments
from .actions import Action
from .background.schema import Ports, Reader
from .background.verify import until
from .controls import number_text
from .result import DONE, FAILED, Result, STOPPED
from .snapshot import Element, Snapshot
from .widget import is_numeric
from .widgetstate import RANGE_SEPARATOR

VALUE_ATTRIBUTE = "AXValue"
DATE_KIND = "datefield"
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
SAME_VALUE = 0.0001     # an app that keeps a value in single precision hands 0.3 back as 0.30000001
HOLDS = "it now holds {held}"
OUT_OF_RANGE = "out of its range {range}: nothing was set"
NUMBER_NOT_TAKEN = "it holds {held} and did not take the value: use the arrow keys, or press a point of it"
DATE_NOT_TAKEN = "it holds {held} and did not take the date: focus it, then use the arrow keys and type each part"


class ValueHost(Protocol):
    reader: Reader

    def _is_stopped(self) -> bool: ...

    def _point_at(self, element: Element, snapshot: Snapshot | None = None) -> bool: ...

    def _verify_target(self, element: Element, snapshot: Snapshot | None, line: str) -> Result | None: ...


@dataclass(frozen=True)
class Setting:
    native: object      # what the control is given, in the type it holds
    wished: float       # the same as a number, to compare with what it holds afterwards
    not_taken: str


def is_number_for(action: Action, element: Element) -> bool:
    """Whether a type line gives a slider or a stepper its number instead of a text to type."""
    return action.verb == "type" and is_numeric(element.kind) and bool(NUMBER.fullmatch((action.text or "").strip()))


def write(host: ValueHost, action: Action, element: Element | None, snapshot: Snapshot | None) -> Result | None:
    """Set the value of a slider, a stepper or a date control and read it back, or None to type the text."""
    if element is None or element.handle is None:
        return None
    setting = _number(action, element) or _date(host, action, element)
    if setting is None:
        return None
    if not _is_in_range(setting.wished, element):
        return Result(FAILED, action.line(), OUT_OF_RANGE.format(range=element.value_range))
    if not host._point_at(element, snapshot):
        return Result(STOPPED, action.line())
    changed = host._verify_target(element, snapshot, action.line())
    if changed is not None:
        return changed

    return _set(host, action, element, setting)


def _number(action: Action, element: Element) -> Setting | None:
    if not is_number_for(action, element):
        return None
    number = float(action.text or "")

    return Setting(number, number, NUMBER_NOT_TAKEN)


def _date(host: ValueHost, action: Action, element: Element) -> Setting | None:
    held = _held(host, element) if element.kind == DATE_KIND else None
    if not moments.is_native_date(held):
        return None
    moment = moments.read_moment(action.text or "", moments.local_moment(held))
    if moment is None:
        return None
    native = held.dateByAddingTimeInterval_(moment.timestamp() - held.timeIntervalSince1970())

    return Setting(native, _amount(native) or 0.0, DATE_NOT_TAKEN)


def _set(host: ValueHost, action: Action, element: Element, setting: Setting) -> Result:
    """Give the control its value and believe only what it holds afterwards: the value, or the nearest it takes."""
    before = _amount(_held(host, element))
    ports = Ports(host.reader.ax, host.reader, None, host._is_stopped)

    ports.accessibility.set_attr(element.handle, VALUE_ATTRIBUTE, setting.native)
    until(ports, lambda: _is_same(_amount(_held(host, element)), setting.wished))
    if host._is_stopped():
        return Result(STOPPED, action.line())

    held = _held(host, element)
    is_taken = _is_same(_amount(held), setting.wished) or _is_nearer(_amount(held), before, setting.wished)
    detail = HOLDS if is_taken else setting.not_taken

    return Result(DONE if is_taken else FAILED, action.line(), detail.format(held=_shown(held)))


def _is_same(after: float | None, wished: float) -> bool:
    return after is not None and math.isclose(after, wished, rel_tol=0.0, abs_tol=SAME_VALUE)


def _is_nearer(after: float | None, before: float | None, wished: float) -> bool:
    return after is not None and before is not None and abs(after - wished) < abs(before - wished)


def _is_in_range(wished: float, element: Element) -> bool:
    if not element.value_range:
        return True
    low, high = element.value_range.split(RANGE_SEPARATOR)

    return float(low) <= wished <= float(high)


def _held(host: ValueHost, element: Element) -> object:
    return host.reader.ax.attr(element.handle, VALUE_ATTRIBUTE)


def _amount(held: object) -> float | None:
    """What a control holds as one number to compare: its own, or the whole minutes of a date."""
    if moments.is_native_date(held):
        return held.timeIntervalSince1970() // 60

    return float(held) if isinstance(held, (int, float)) and not isinstance(held, bool) else None


def _shown(held: object) -> str:
    if isinstance(held, (int, float)):
        return number_text(held)

    return moments.shown(held) or "no value"
