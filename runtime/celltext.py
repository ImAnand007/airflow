from __future__ import annotations

from vendor.opendive.mac import tree as T

MAX_NODES = 512
MAX_DEPTH = 12
MAX_CELLS = 64
MAX_PIECES = 32

_EXCLUDED_ROLES = frozenset({
    "AXWebArea",
    "AXButton", "AXCheckBox", "AXRadioButton", "AXPopUpButton", "AXMenuButton", "AXComboBox",
    "AXSlider", "AXTextField", "AXTextArea", "AXSearchField", "AXSwitch", "AXToggle",
    "AXDisclosureTriangle", "AXIncrementor", "AXTab", "AXMenu", "AXMenuBar", "AXMenuBarItem",
    "AXMenuItem", "AXScrollBar", "AXValueIndicator", "AXProgressIndicator", "AXBusyIndicator",
    "AXSplitter", "AXGrowArea", "AXColorWell", "AXDockItem", "AXColumn", "AXRuler",
    "AXDateTimeArea", "AXDateField", "AXTimeField", "AXSecureTextField", "AXPasswordField",
    "AXSecureTextArea",
})
_TEXT_ROLES = frozenset({"AXStaticText", "AXHeading", "AXLink"})

type Node = dict


def _role(node: Node) -> str:
    role = node.get("role")
    return role if isinstance(role, str) else ""


def _is_excluded_string(value: object) -> bool:
    return isinstance(value, str) and value in _EXCLUDED_ROLES


def _is_omitted(node: Node) -> bool:
    if node.get("unread") or node.get("offscreen") or node.get("hidden") or node.get("secure"):
        return True
    return _is_excluded_string(node.get("role")) or _is_excluded_string(node.get("subrole"))


def _children(node: Node) -> list[object]:
    children = node.get("children")
    return list(children) if isinstance(children, (list, tuple)) else []


def _push_children(stack: list[tuple[object, int]], node: Node, depth: int) -> None:
    if depth >= MAX_DEPTH:
        return
    for child in reversed(_children(node)):
        stack.append((child, depth + 1))


def _cells(row: Node) -> list[Node]:
    cells: list[Node] = []
    stack: list[tuple[object, int]] = []
    _push_children(stack, row, 0)
    visited = 0
    while stack and visited < MAX_NODES and len(cells) < MAX_CELLS:
        node, depth = stack.pop()
        visited += 1
        if not isinstance(node, dict) or _is_omitted(node):
            continue
        role = _role(node)
        if role == "AXRow":
            continue
        if role == "AXCell":
            cells.append(node)
            continue
        _push_children(stack, node, depth)
    return cells


def _node_text(node: Node, role: str) -> str:
    if role == "AXStaticText":
        return T.clean(node.get("value")) or T.clean(node.get("title"))
    if role in ("AXHeading", "AXLink"):
        return T.clean(node.get("title")) or T.clean(node.get("description"))
    return ""


def _descendant_text(cell: Node) -> str:
    pieces: list[str] = []
    seen: set[str] = set()
    stack: list[tuple[object, int]] = []
    _push_children(stack, cell, 0)
    visited = 0
    while stack and visited < MAX_NODES and len(pieces) < MAX_PIECES:
        node, depth = stack.pop()
        visited += 1
        if not isinstance(node, dict) or _is_omitted(node):
            continue
        role = _role(node)
        if role in ("AXRow", "AXCell"):
            continue
        text = _node_text(node, role)
        if text:
            if text not in seen:
                seen.add(text)
                pieces.append(text)
            if role in _TEXT_ROLES:
                continue
        _push_children(stack, node, depth)
    return " ".join(pieces)


def cell_text(cell: Node) -> str:
    """The readable text of one table cell, preferring its own value then title."""
    if not isinstance(cell, dict) or _is_omitted(cell):
        return ""
    direct = T.clean(cell.get("value")) or T.clean(cell.get("title"))
    if direct:
        return direct
    return _descendant_text(cell)


def row_text(row: Node) -> str:
    """The text of a table row: its cells in order, or its title when no cell has text."""
    if not isinstance(row, dict) or _is_omitted(row):
        return ""
    texts = [cell_text(cell) for cell in _cells(row)]
    cells = [text for text in texts if text]
    if cells:
        return " | ".join(cells)
    return T.clean(row.get("title"))
