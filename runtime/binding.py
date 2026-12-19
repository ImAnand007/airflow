from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Protocol, TypedDict

from vendor.opendive.mac.tree import MAX_TEXT


class Node(TypedDict, total=False):
    _ax: object
    role: str
    url: str
    children: list[Node]
    offscreen: bool
    in_web: bool


class Accessibility(Protocol):
    def app_element(self, pid: int) -> object: ...

    def attr_raw(self, handle: object, name: str) -> object: ...

    def attr(self, handle: object, name: str) -> object: ...


@dataclass(frozen=True)
class Binding:
    window: object
    path: tuple[int, ...] = ()
    page: object | None = None
    url: str = ""

    @classmethod
    def capture(cls, tree: Node) -> Binding | None:
        """Remember the exact window and the visible document's path without another AX walk."""
        window = tree.get("_ax")
        if window is None:
            return None

        queue: deque[tuple[Node, tuple[int, ...]]] = deque([(tree, ())])
        while queue:
            node, path = queue.popleft()
            if node.get("offscreen"):
                continue
            if node.get("role") == "AXWebArea" and node.get("_ax") is not None:
                return cls(window, path, node["_ax"], node.get("url", ""))
            if node.get("in_web"):
                continue

            queue.extend((child, (*path, index)) for index, child in enumerate(node.get("children", [])))

        return cls(window)

    def matches(self, accessibility: Accessibility, pid: int) -> bool:
        """Verify the active window and document, including duplicate tabs with equal URLs."""
        try:
            application = accessibility.app_element(pid)
            window = accessibility.attr_raw(application, "AXFocusedWindow")
            if window is None:
                window = accessibility.attr_raw(application, "AXMainWindow")
            if window != self.window:
                return False

            return self.page is None or self._matches_page(accessibility)
        except (AttributeError, IndexError, TypeError, ValueError, RuntimeError, OSError):
            return False

    def _matches_page(self, accessibility: Accessibility) -> bool:
        handle = self.window
        for index in self.path:
            children = accessibility.attr_raw(handle, "AXChildren")
            if not children or index >= len(children):
                return False
            handle = children[index]

        if handle != self.page:
            return False
        current = accessibility.attr(handle, "AXURL")
        if not current:
            return not self.url

        return isinstance(current, str) and len(current) <= MAX_TEXT and current == self.url
