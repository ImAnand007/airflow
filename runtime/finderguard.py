from __future__ import annotations

from typing import Protocol

from .snapshot import Element
from .deixis.ontop import HitTester
from .droprisk import grip

_ANCESTORS = 8


class Services(Protocol):
    def AXUIElementCopyElementAtPosition(self, app: object, x: float, y: float, output: None) -> tuple[int, object]: ...


class Accessibility(Protocol):
    AS: Services

    def app_element(self, pid: int) -> object: ...

    def attr_raw(self, handle: object, name: str) -> object: ...


class FinderScreen:
    def __init__(self, accessibility: Accessibility) -> None:
        self.accessibility = accessibility

    def element_at(self, pid: int, x: float, y: float) -> object | None:
        """Hit-test through the reader's accessibility bridge."""
        application = self.accessibility.app_element(pid)
        error, hit = self.accessibility.AS.AXUIElementCopyElementAtPosition(application, x, y, None)

        return hit if error == 0 else None

    def attr_raw(self, handle: object, name: str) -> object:
        """Read an unconverted accessibility attribute."""
        return self.accessibility.attr_raw(handle, name)


class FinderGuard:
    def __init__(self, screen: HitTester, pid: int) -> None:
        self.screen = screen
        self.pid = pid

    def matches(self, source: Element, destination: Element) -> bool:
        """Require the named objects at both drag points and no extra selected rows."""
        if not self.pid or source.handle == destination.handle:
            return False

        try:
            return self._hits(source) and self._hits(destination) and self._only_source(source)
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            return False

    def _hits(self, element: Element) -> bool:
        if element.handle is None or element.seen or element.offscreen or element.subrole == "AXZoomButton":
            return False

        hit = self.screen.element_at(self.pid, *grip(element))
        for _ in range(_ANCESTORS):
            if hit is None:
                return False
            if hit == element.handle:
                return True

            hit = self.screen.attr_raw(hit, "AXParent")

        return False

    def _only_source(self, source: Element) -> bool:
        if source.kind not in ("row", "cell"):
            return True

        row = source.handle if source.kind == "row" else self.screen.attr_raw(source.handle, "AXParent")
        if row is None:
            return False

        parent = row
        for _ in range(_ANCESTORS):
            parent = self.screen.attr_raw(parent, "AXParent")
            if parent is None:
                return False

            selected = self.screen.attr_raw(parent, "AXSelectedRows")
            if selected is not None:
                return _is_only_selected_row(selected, row)

        return False


def _is_only_selected_row(selected: object, row: object) -> bool:
    """Whether the host's selection array holds exactly `row` (an NSArray is not a plain list)."""
    if isinstance(selected, (str, bytes)):
        return False

    try:
        rows = list(selected)
    except TypeError:
        return False

    return len(rows) == 1 and rows[0] == row
