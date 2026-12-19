from __future__ import annotations

from collections.abc import Callable, Iterator

from vendor.opendive.mac import tree as T

LABEL_ATTRIBUTES = ("title", "description", "placeholder", "help")
LABEL_CHARACTER_LIMIT = 80
DESCENDANT_CHARACTER_LIMIT = 60
DESCENDANT_LIMIT = 4
DESCENDANT_TEXT_ROLES = ("AXStaticText", "AXTextField")
MODIFIER_BITS = ((8, None), (1, "shift"), (2, "alt"), (4, "ctrl"))
NO_COMMAND_BIT = 8

_MARKS = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"))


def plain(text: object) -> str:
    """Text without the invisible marks some apps put between characters."""
    return T.clean(text.translate(_MARKS)) if isinstance(text, str) else ""


def label(node: dict) -> str:
    """The first name an element carries in its own attributes, or an empty string."""
    for key in LABEL_ATTRIBUTES:
        text = plain(node.get(key))
        if text:
            return text[:LABEL_CHARACTER_LIMIT]

    return ""


def descendant_text(node: dict, is_secure_subrole: Callable[[str], bool],
                    limit: int = DESCENDANT_LIMIT) -> str:
    """The text an element holds, joined in reading order, skipping secure fields."""
    parts: list[str] = []
    for child in T.iter_nodes(node):
        if child is node or is_secure_subrole(child.get("subrole", "")):
            continue
        text = _child_text(child)
        if text and text not in parts:
            parts.append(text[:DESCENDANT_CHARACTER_LIMIT])
            if len(parts) >= limit:
                break

    return " | ".join(parts)


def _child_text(node: dict) -> str:
    text = node.get("value")
    if node.get("role") in DESCENDANT_TEXT_ROLES and isinstance(text, str):
        text = plain(text)
    else:
        text = ""

    return text or plain(node.get("title")) or plain(node.get("description"))


def shortcut(node: dict) -> str:
    """The keyboard shortcut of a menu item, such as cmd+shift+n, or an empty string."""
    character = node.get("cmd_char")
    if not isinstance(character, str) or not character.strip():
        return ""

    modifiers = _modifier_bits(node.get("cmd_modifiers"))
    parts = [] if modifiers & NO_COMMAND_BIT else ["cmd"]
    parts += [name for bit, name in MODIFIER_BITS[1:] if modifiers & bit]

    return "+".join(parts + [character.lower()])


def _modifier_bits(encoded: object) -> int:
    modifiers = encoded or 0
    try:
        return int(modifiers)
    except (TypeError, ValueError):
        return 0


def with_regions(tree: dict) -> Iterator[tuple[dict, str]]:
    """Pre-order walk yielding each node and its nearest enclosing page landmark."""
    stack = [(tree, "")]
    while stack:
        node, region = stack.pop()
        if not isinstance(node, dict) or node.get("unread"):
            continue
        subrole = node.get("subrole", "")
        if isinstance(subrole, str) and subrole.startswith("AXLandmark"):
            region = subrole[len("AXLandmark"):].lower()
        yield node, region
        for child in reversed(node.get("children") or ()):
            stack.append((child, region))
