from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping

from vendor.opendive.mac import tree as T

# Interactive controls: a name for the executor, not text for a reader. Their subtree is left
# alone too, or a button's own label would leak into the page as prose.
CONTROL_ROLES = {
    "AXButton", "AXCheckBox", "AXRadioButton", "AXPopUpButton", "AXMenuButton", "AXComboBox",
    "AXSlider", "AXTextField", "AXTextArea", "AXSearchField", "AXSwitch", "AXToggle",
    "AXDisclosureTriangle", "AXIncrementor", "AXTab", "AXMenu", "AXMenuBar", "AXMenuBarItem",
    "AXMenuItem", "AXScrollBar", "AXValueIndicator", "AXProgressIndicator", "AXBusyIndicator",
    "AXSplitter", "AXGrowArea", "AXColorWell", "AXDockItem", "AXColumn", "AXRuler",
}


NONCONTENT_REGIONS = frozenset({"banner", "navigation", "sidebar", "search", "contentinfo"})
DOCUMENT_ROLES = frozenset({"AXHeading", "AXLink", "AXStaticText", "AXRow", "AXCell"})
DOCUMENT_LABELS = 400
MAX_LABELS = 60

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
    if not isinstance(text, str):
        return ""

    return T.clean(text if text.isascii() else text.translate(_MARKS))


def label(node: dict) -> str:
    """The first name an element carries in its own attributes, or an empty string."""
    for key in LABEL_ATTRIBUTES:
        text = plain(node.get(key))
        if text:
            return text[:LABEL_CHARACTER_LIMIT]

    return ""


def live_name(attributes: Mapping[str, object], names: Iterable[str]) -> str:
    """The first of these live attributes that names an element, written as a read writes its label."""
    texts = (plain(attributes.get(name)) for name in names)

    return next((text[:LABEL_CHARACTER_LIMIT] for text in texts if text), "")


def descendant_text(node: dict, secure: frozenset[str],
                    limit: int = DESCENDANT_LIMIT) -> str:
    """The text an element holds, joined in reading order, skipping secure fields."""
    parts: list[str] = []
    for child, _, protected, _ in with_regions(node, secure):
        if child is node or protected:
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


def is_protected(node: dict, secure: frozenset[str]) -> bool:
    """Identify a protected control even when the reader only marks its role."""
    role, subrole = node.get("role", ""), node.get("subrole", "")
    if not isinstance(role, str) or not isinstance(subrole, str):
        return True

    return bool(node.get("secure") or role in secure or subrole in secure)


def with_regions(tree: dict, secure: frozenset[str]) -> Iterator[tuple[dict, str, bool, bool]]:
    """Keep landmark, protection and document context during the same tree walk."""
    stack = [(tree, "", True)]
    while stack:
        node, region, content = stack.pop()
        if not isinstance(node, dict) or node.get("unread"):
            continue
        subrole = node.get("subrole", "")
        if subrole in ("AXSidebar", "AXSourceList"):
            region = "sidebar"
        elif isinstance(subrole, str) and subrole.startswith("AXLandmark"):
            region = subrole[len("AXLandmark"):].lower()
        protected = is_protected(node, secure)
        content = (content and not protected and region not in NONCONTENT_REGIONS
                   and node.get("role") not in CONTROL_ROLES and node.get("role") != "AXToolbar"
                   and not node.get("offscreen"))
        yield node, region, protected, content
        if protected:
            continue

        for child in reversed(node.get("children") or ()):
            stack.append((child, region, content))


class StaticText:
    def __init__(self, document: bool = False) -> None:
        self.document = document
        self.labels: list[str] = []
        self.whole: dict[str, None] = {}      # every text in full, also past what a planner is shown
        self.excluded: set[int] = set()
        self.out_of_view: dict[str, None] = {}
        self._positions: dict[str, int] = {}

    def pass_by(self, node: dict, protected: bool) -> None:
        """Keep apart what a page says where it is scrolled out of view: only what a step adds there is told."""
        label = "" if protected or node.get("role") != "AXStaticText" else plain(node.get("value"))
        if label:
            self.out_of_view[label] = None

    def add(self, node: dict, content: bool) -> None:
        """Keep planner labels while distinguishing matches from page content."""
        if self.document and (not content or len(self.labels) >= DOCUMENT_LABELS):
            return

        label = _document_label(node) if self.document else plain(node.get("value")) or plain(node.get("title"))
        if not label:
            return

        self.whole[label] = None
        index = self._positions.get(label)
        if index is not None:
            if content:
                self.excluded.discard(index)
            return

        if len(self.labels) >= (DOCUMENT_LABELS if self.document else MAX_LABELS):
            return

        index = len(self.labels)
        self._positions[label] = index
        self.labels.append(label if self.document else label[:LABEL_CHARACTER_LIMIT])
        if not content:
            self.excluded.add(index)


def _document_label(node: dict) -> str:
    role = node.get("role")
    if role in {"AXHeading", "AXLink"}:
        text = node.get("title") or node.get("description")
    else:
        text = node.get("value") or node.get("title")

    if not isinstance(text, str):
        return ""

    # The reader may have cut the final word at its attribute limit.
    if len(text) >= T.MAX_TEXT:
        parts = text[:T.MAX_TEXT].rsplit(None, 1)
        text = parts[0] if len(parts) == 2 else ""

    return plain(text)
