from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from . import ground

if TYPE_CHECKING:
    from .pictureencoding import Picture
    from .planner import Call
    from .snapshot import Element, Snapshot

# A page's drawing surface (a whiteboard, a diagram editor, a map) is one big picture with no name:
# nothing in it can be pressed, but shapes are made by dragging from one point to another inside it.
SURFACE_KIND = "canvas"
SURFACE_ROLES = ("AXImage",)
# Content laid over a surface does not block a drag across it when it is a plain container or
# static content with no name: a group, a text or a picture. A browser advertises a press on every
# node of a page, so what the node offers says nothing here and the layer is told by its geometry.
PASSIVE_ROLES = ("AXGroup", "AXStaticText", "AXImage")
# What a page is inside: a picture is a surface only when it is drawn on a page and not on a window.
WEB_AREA_ROLE = "AXWebArea"
# Smaller than this it is a picture on a page, not something to draw on.
MINIMUM_WIDTH_IN_POINTS = 480
MINIMUM_HEIGHT_IN_POINTS = 320
# Page landmarks that are navigation or site chrome, not the page body.
PAGE_CHROME_REGIONS = frozenset({"banner", "navigation", "sidebar", "search", "contentinfo", "complementary"})


def is_web_document(snapshot: Snapshot) -> bool:
    """Whether the snapshot shows a web document, with or without readable page content."""
    binding = snapshot.binding
    if binding is not None and (binding.page is not None or binding.url):
        return True
    if any(element.in_web for element in snapshot.elements):
        return True

    from .draftprivacy import is_browser_bundle

    return is_browser_bundle((snapshot.app or {}).get("bundle_id"))


def is_page_content(element: Element) -> bool:
    """Whether a page element is content in the page body rather than browser or site chrome."""
    return bool(element.in_web and element.region not in PAGE_CHROME_REGIONS)


def is_surface(node: dict, label: str) -> bool:
    """Whether a node of a page is a surface to draw on: a large picture that has no name."""
    frame = node.get("frame")
    if label or node.get("role") not in SURFACE_ROLES or not node.get("in_web") or node.get("offscreen"):
        return False
    return bool(frame) and frame[2] >= MINIMUM_WIDTH_IN_POINTS and frame[3] >= MINIMUM_HEIGHT_IN_POINTS


def is_passive(role: object, name: str) -> bool:
    """Whether what a point hits is plain content laid over a surface and not a control on it."""
    return isinstance(role, str) and role in PASSIVE_ROLES and not name


# A surface is what the page is, not something on it: it takes at least this share of the page.
SHARE_OF_ITS_PAGE = 0.6


def fills_its_page(frame: list, page_area: float) -> bool:
    """Whether a nameless picture is the page's own working surface and not an illustration on it.
    A page whose size is not known (0) is given the benefit: the size limits already hold."""
    return page_area <= 0 or frame[2] * frame[3] >= SHARE_OF_ITS_PAGE * page_area


# A page sometimes stacks two nameless page-filling drawing surfaces: the read keeps the first as the
# surface and the hit test answers with the other, and being siblings no ancestor chain links them.
# They are one surface to a person while the second covers this much of the one that was read.
SAME_SURFACE_SHARE = 0.9


def covers(frame: object, other: object) -> bool:
    """Whether one frame covers almost all of another, over the same place on the screen."""
    if not ground.is_frame(frame) or not ground.is_frame(other):
        return False
    area = other[2] * other[3]

    return area > 0 and shared_area(frame, other) >= SAME_SURFACE_SHARE * area


def shared_area(frame: list, other: list) -> float:
    """The area two frames have in common, 0 when they do not touch."""
    width = min(frame[0] + frame[2], other[0] + other[2]) - max(frame[0], other[0])
    height = min(frame[1] + frame[3], other[1] + other[3]) - max(frame[1], other[1])
    if width <= 0 or height <= 0:
        return 0.0

    return width * height


def surface_label(frame: list) -> str:
    """What a planner reads for a surface: how many points wide and high it is, which is all it
    needs to choose the points a drag goes between."""
    return f"drawing surface {round(frame[2])} wide {round(frame[3])} high"


def window_label(frame: list) -> str:
    """The same, for a whole window that is given to a planner as a picture."""
    return f"the whole window {round(frame[2])} wide {round(frame[3])} high"


def point_inside(frame: list, point: tuple[int, int]) -> tuple[float, float] | None:
    """A point of an element on the screen, given from its top-left corner; None outside it."""
    x, y, width, height = frame
    if not (0 <= point[0] <= width and 0 <= point[1] <= height):
        return None
    return x + point[0], y + point[1]


def pictured_frame(snapshot: Snapshot, picture: Picture | None) -> list[float] | None:
    """The place of the element a picture shows: the corner the points of that picture are counted from."""
    element = snapshot.get(picture.element_id) if picture is not None else None
    if element is None:
        return None

    return element.frame if ground.is_frame(element.frame) else None


def sent_frame(snapshot: Snapshot, picture: Picture | None, call: Call | None) -> list[float] | None:
    """The corner a reply's points are counted from: the picture's, only when the reply carried it."""
    if picture is None or call is None or not call.has_picture:
        return None

    return pictured_frame(snapshot, picture)


def points_inside(frame: list, start: tuple[int, int], end: tuple[int, int]) -> tuple[float, float, float, float] | None:
    """The two points of a drag on the screen, given from the element's top-left corner; None when
    either of them falls outside the element, so a drag never lands on whatever is beside it."""
    x, y, width, height = frame
    for px, py in (start, end):
        if not (0 <= px <= width and 0 <= py <= height):
            return None
    return x + start[0], y + start[1], x + end[0], y + end[1]


def unique(snapshot: Snapshot) -> Element | None:
    """Choose a crop only when the window has a single visible surface."""
    candidates = [element for element in snapshot.elements
                  if element.kind == SURFACE_KIND and element.frame and not element.offscreen and not element.seen]
    return candidates[0] if len(candidates) == 1 else None


# How many elements up from a point a hit test is followed before it is believed to have missed the
# element it is being compared with. A page puts a group or a wrapper around what it draws, so the
# hit is rarely the element itself; past this many steps it is something else on the page.
MAX_ANCESTORS = 8


def reaches(start: object, target: object, parent: Callable[[object], object | None],
            limit: int = MAX_ANCESTORS) -> bool:
    """Whether `target` is `start` or one of the at most `limit` elements it is inside."""
    node: object | None = start
    for _ in range(limit):
        if node is None:
            return False
        if node == target:
            return True

        node = parent(node)

    return False


def holds(hit: object, handle: object, parent: Callable[[object], object | None]) -> bool:
    """Whether what was found at a point is the element, something inside it, or what wraps it.

    A hit test on a page's drawing surface answers with a group drawn inside it or a wrapper around
    it rather than the surface itself, so either ancestor chain reaching the other counts as a hit.
    """
    if hit is None or handle is None:
        return False

    return reaches(hit, handle, parent) or reaches(handle, hit, parent)


def shares_ancestor(one: object, other: object, parent: Callable[[object], object | None],
                    limit: int = MAX_ANCESTORS) -> bool:
    """Whether two elements are cousins under one ancestor within `limit` steps of each other.

    A page lays content over its surface as a sibling under the group that wraps both, so neither
    ancestor chain reaches the other; the shared ancestor is what ties the content to the surface.
    """
    known = _ancestor_set(other, parent, limit)
    node: object | None = one
    for _ in range(limit):
        if node is None:
            return False
        if node in known:
            return True

        node = parent(node)

    return False


def _ancestor_set(start: object, parent: Callable[[object], object | None], limit: int) -> set[object]:
    """The element and the at most `limit` elements it is inside, as a set of handles."""
    found: set[object] = set()
    node: object | None = start
    for _ in range(limit):
        if node is None:
            break
        found.add(node)
        node = parent(node)

    return found
