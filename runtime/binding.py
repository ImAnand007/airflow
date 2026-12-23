from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol, TypedDict

from . import openfile
from vendor.opendive.mac.tree import MAX_TEXT

EVERY_CHILD = "every_child"     # all the children of a node a walk read only some of: a sheet, the visible rows


class Node(TypedDict, total=False):
    _ax: object
    role: str
    url: str
    children: list[Node]
    every_child: Sequence[object] | None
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
    file: str = field(default="", compare=False, repr=False)     # what the window shows, when it is a file: "~/a.png"

    @classmethod
    def capture(cls, tree: Node, accessibility: Accessibility | None = None) -> Binding | None:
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
                return cls._capture_page(window, node, _live_path(tree, path), accessibility)
            if node.get("in_web"):
                continue

            queue.extend((child, (*path, index)) for index, child in enumerate(node.get("children", [])))

        return cls(window, file=openfile.file_of(accessibility, window) or openfile.folder_shown(tree))

    @classmethod
    def _capture_page(cls, window: object, node: Node, path: tuple[int, ...],
                      accessibility: Accessibility | None) -> Binding:
        url = _page_address(accessibility, node)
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
        current = _live_address(accessibility, handle)
        if current is None:
            return self.url == ""
        if not isinstance(current, str):
            return False
        if current == "":
            return self.url == ""

        return current == self.url


def _live_path(tree: Node, path: tuple[int, ...]) -> tuple[int, ...]:
    """A path in the tree, by the place each node has among all the children its parent answers live."""
    places: list[int] = []
    node = tree
    for index in path:
        every_child, node = node.get(EVERY_CHILD), node["children"][index]
        places.append(_place_among(every_child, node, index))

    return tuple(places)


def _place_among(every_child: Sequence[object] | None, node: Node, index: int) -> int:
    try:
        return every_child.index(node["_ax"]) if every_child else index
    except ValueError:
        return index


def _page_address(accessibility: Accessibility | None, node: Node) -> object:
    """The document address at capture: the tree's own value, reread whole only when it was cut."""
    url = node.get("url")
    if accessibility is None or _is_whole(url):
        return _as_address(url)

    live = _raw_attribute(accessibility, node["_ax"], "AXURL")
    return _as_address(url if live is None else live)


def _is_whole(value: object) -> bool:
    """Whether a tree's address could not have been cut at the host's text limit."""
    return not isinstance(value, str) or len(value) < MAX_TEXT


def _live_address(accessibility: Accessibility, handle: object) -> object:
    raw = _raw_attribute(accessibility, handle, "AXURL")
    if raw is None or isinstance(raw, str):
        return raw

    text = _absolute_string(raw)
    return raw if text is None else text


def _raw_attribute(accessibility: Accessibility, handle: object, name: str) -> object:
    """One attribute as the host hands it over, falling back to the converted read when it is None."""
    try:
        raw = accessibility.attr_raw(handle, name)
    except Exception:
        raw = None
    if raw is not None:
        return raw

    try:
        return accessibility.attr(handle, name)
    except Exception:
        return None


def _as_address(value: object) -> object:
    if isinstance(value, str):
        return value

    text = _absolute_string(value)
    return value if text is None else text


def _absolute_string(value: object) -> str | None:
    try:
        absolute_string = getattr(value, "absoluteString", None)
        if callable(absolute_string):
            absolute_string = absolute_string()
    except Exception:
        return None

    return absolute_string if isinstance(absolute_string, str) else None


class Titled(Protocol):
    window: str
    binding: Binding | None


def is_same_title(before: Titled, after: Titled) -> bool:
    """Whether two reads name the same content: a page does by its address, as its title may count what happens."""
    if before.window == after.window:
        return True

    page = before.binding
    return page is not None and page.page is not None and bool(page.url) and page == after.binding
