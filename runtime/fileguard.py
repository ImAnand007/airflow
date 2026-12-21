from __future__ import annotations

from typing import Protocol

from . import surface
from .backgroundedit import attribute_text
from .snapshot import Element
from .deixis.ontop import HitTester
from .droprisk import grip

# The attributes a host exposes for the file an element stands for: its URL or its file name.
FILE_ADDRESS_ATTRIBUTES = ("AXURL", "AXFilename")
# The kinds a list of files shows when the address cannot be read.
FILE_KINDS = ("row", "cell", "file", "icon")


class Services(Protocol):
    def AXUIElementCopyElementAtPosition(self, app: object, x: float, y: float, output: None) -> tuple[int, object]: ...


class Accessibility(Protocol):
    AS: Services

    def app_element(self, pid: int) -> object: ...

    def attr(self, handle: object, name: str) -> object: ...

    def attr_raw(self, handle: object, name: str) -> object: ...


def file_address(accessibility: Accessibility, handle: object) -> str | None:
    """The file an element stands for: the URL or the file name the host reads for it, or None."""
    for name in FILE_ADDRESS_ATTRIBUTES:
        address = attribute_text(accessibility, handle, name)
        if address and address.strip():
            return address.strip()

    return None


def stands_for_a_file(accessibility: Accessibility, element: Element) -> bool:
    """Whether an element stands for a file, whatever app shows it: it carries a file address.

    A host that cannot be asked about files at all keeps the kinds a list of files shows guarded,
    so a drag is never left unverified because the platform cannot answer.
    """
    if element.handle is None:
        return False
    if not callable(getattr(accessibility, "attr_raw", None)):
        return element.kind in FILE_KINDS

    return file_address(accessibility, element.handle) is not None


def needs_the_guard(accessibility: Accessibility, source: Element, installs: bool) -> bool:
    """Whether a drag of this element is verified at both ends before it is dispatched: it moves a
    file, or it installs something."""
    return installs or stands_for_a_file(accessibility, source)


def guard_for(accessibility: Accessibility, pid: int) -> FileGuard:
    """A guard over this host: its own hit test when it has one, else the accessibility bridge."""
    screen = accessibility if callable(getattr(accessibility, "element_at", None)) else FileScreen(accessibility)

    return FileGuard(screen, pid)


class FileScreen:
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


class FileGuard:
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

        return surface.reaches(hit, element.handle, lambda handle: self.screen.attr_raw(handle, "AXParent"))

    def _only_source(self, source: Element) -> bool:
        if source.kind not in ("row", "cell"):
            return True

        row = source.handle if source.kind == "row" else self.screen.attr_raw(source.handle, "AXParent")
        if row is None:
            return False

        parent = row
        for _ in range(surface.MAX_ANCESTORS):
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
