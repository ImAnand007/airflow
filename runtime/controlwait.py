from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from .actions import Action
from .ax_labels import LABEL_CHARACTER_LIMIT, plain
from .binding import Accessibility
from .controls import reports_selected, short_kind
from .livecontrol import live_attrs
from .plancontext import snapshot_is_current
from .progress.edits import TOGGLES, build
from .snapshot import Element, Snapshot

STATE_ATTRIBUTES = ("AXWindow", "AXRole", "AXEnabled", "AXTitle", "AXValue")


class ControlAccess(Accessibility, Protocol):
    def pid_of(self, handle: object) -> int | None: ...

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]: ...


class ControlReader(Protocol):
    ax: ControlAccess

    def front(self) -> dict | None: ...

    def pump(self, seconds: float) -> None: ...


@dataclass(frozen=True)
class Selection:
    snapshot: Snapshot
    element: Element
    pid: int
    expected: bool

    def observed(self, reader: ControlReader) -> bool:
        """Require an explicit binary state in the original control and active window."""
        if not snapshot_is_current(self.snapshot, reader):
            return False

        try:
            if reader.ax.pid_of(self.element.handle) != self.pid:
                return False
            raw = live_attrs(reader.ax, self.element.handle, list(STATE_ATTRIBUTES))
            return self._matches(raw) and snapshot_is_current(self.snapshot, reader)
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            return False

    def _matches(self, raw: dict[str, object]) -> bool:
        binding = self.snapshot.binding
        if binding is None or raw.get("AXWindow") != binding.window:
            return False
        if raw.get("AXRole") != self.element.role or not reports_selected(raw.get("AXEnabled")):
            return False
        if plain(raw.get("AXTitle")) != self.element.label:
            return False

        value = raw.get("AXValue")
        if isinstance(value, str):
            return value == str(int(self.expected))
        return isinstance(value, (int, float)) and value == int(self.expected)

    def wait(self, reader: ControlReader, duration: float, interval: float,
             stopped: Callable[[], bool]) -> None:
        """Shorten the delay only after two matching reads separated by a quiet interval."""
        if not 0 < 2 * interval < duration:
            reader.pump(duration)
            return

        remaining = duration
        for _ in range(2):
            if stopped():
                return
            reader.pump(interval)
            remaining -= interval
            if stopped():
                return
            if not self.observed(reader):
                break
        else:
            return

        if not stopped():
            reader.pump(remaining)


def selection(action: Action, snapshot: Snapshot) -> Selection | None:
    """Find a visible native control with one predictable state after a direct press."""
    if action.verb != "press" or action.target is None or action.start is not None:
        return None
    if not snapshot.binding or snapshot.binding.page is not None:
        return None
    if snapshot.dialog or snapshot.scope or snapshot.context_menu:
        return None

    element = snapshot.get(action.target)
    if not element or element.in_web or element.child_derived or not element.label:
        return None
    if element.kind not in TOGGLES and element.kind != "radio":
        return None
    if short_kind(element.role) != element.kind or len(element.label) >= LABEL_CHARACTER_LIMIT:
        return None

    edit = build(action, snapshot)
    if edit is None or not isinstance(edit.expected, bool):
        return None

    return Selection(snapshot, element, edit.pid, edit.expected)
