from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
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
    _url_is_valid: bool = field(default=True, repr=False)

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
                return cls._capture_page(window, node, path)
            if node.get("in_web"):
                continue

            queue.extend((child, (*path, index)) for index, child in enumerate(node.get("children", [])))

        return cls(window)

    @classmethod
    def _capture_page(cls, window: object, node: Node, path: tuple[int, ...]) -> Binding:
        url = node.get("url")
        if url is None:
            return cls(window, path, node["_ax"], "")
        if not isinstance(url, str):
            return cls(window, path, node["_ax"], _url_is_valid=False)
        return cls(window, path, node["_ax"], url)

    def matches(self, accessibility: Accessibility, pid: int) -> bool:
        """Verify the active window and document, including duplicate tabs with equal URLs."""
        try:
            application = accessibility.app_element(pid)
            window = accessibility.attr_raw(application, "AXFocusedWindow")
            if window is None:
                window = accessibility.attr_raw(application, "AXMainWindow")
            if window is None or self.window is None or window != self.window:
                return False

            return self.page is None or self._matches_page(accessibility)
        except (AttributeError, IndexError, TypeError, ValueError, RuntimeError, OSError):
            return False

    def _matches_page(self, accessibility: Accessibility) -> bool:
        if not self._url_is_valid or not isinstance(self.url, str):
            return False

        handle = self.window
        for index in self.path:
            children = accessibility.attr_raw(handle, "AXChildren")
            if not children or index >= len(children):
                return False
            handle = children[index]

        if handle != self.page:
            return False
        current = accessibility.attr(handle, "AXURL")
        if current is None:
            return self.url == ""
        if not isinstance(current, str):
            return False
        if current == "":
            return self.url == ""

        return len(current) <= MAX_TEXT and current == self.url
