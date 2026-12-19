"""The text of what is in front, read from the accessibility tree.

The agent finds the controls of a window in the snapshot; to answer a question about a page,
or to copy a paragraph from it, it also needs the page's words. This module turns the tree
`runtime.axtree` already walks into plain text, in reading order:

    text = pagetext.read(reader)["text"]
    quote = pagetext.find(text, "política de privacidad")
    selection = pagetext.selected(reader)

`text_of` is pure: it takes the neutral tree (a plain dict) and nothing else, so it is tested
with trees written by hand. `read` is the only part that talks to the Mac, and it does so
through the `reader` it is given: tests pass a fake and no window is touched.

Only what a person can read is kept. Controls (buttons, fields) are named elsewhere, in the
snapshot, and are not page text; a page with nothing but controls falls back to their labels.
When a page marks a main landmark, the site's menus, banners and footer are left out: the
question about a page is a question about its content, not about its chrome.
"""
from __future__ import annotations

import re
import time

from vendor.opendive.mac import tree as T
from vendor.opendive.mac.walk import Limits

from . import lang as L

MAX_CHARS = 12000
TRUNCATED = "[... more below]"
# Page landmarks whose content is chrome, not content, once the page names a main one.
_NAV = {"banner", "navigation", "contentinfo"}

# Interactive controls: a name for the executor, not text for a reader. Their subtree is left
# alone too, or a button's own label would leak into the page as prose.
_CONTROLS = {
    "AXButton", "AXCheckBox", "AXRadioButton", "AXPopUpButton", "AXMenuButton", "AXComboBox",
    "AXSlider", "AXTextField", "AXTextArea", "AXSearchField", "AXSwitch", "AXToggle",
    "AXDisclosureTriangle", "AXIncrementor", "AXTab", "AXMenu", "AXMenuBar", "AXMenuBarItem",
    "AXMenuItem", "AXScrollBar", "AXValueIndicator", "AXProgressIndicator", "AXBusyIndicator",
    "AXSplitter", "AXGrowArea", "AXColorWell", "AXDockItem", "AXColumn", "AXRuler",
}


class _Lines:
    """The page's text while it is assembled.

    Paragraphs are built from inline pieces: two static texts whose parent is the same node are
    one paragraph, a different parent starts a new line. `prev` is the text last put out, since
    menus and pages repeat the same label and it should be written once.
    """

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.cur = ""
        self.para_parent = None
        self.bullet_pending = False
        self.bullet_parent = None
        self.prev = ""

    def flush(self) -> None:
        line = self.cur.strip()
        if line:
            self.lines.append(line)
        self.cur = ""

    def inline(self, piece: str, parent) -> None:
        if piece == self.prev:
            return
        self.prev = piece
        if self.cur and self.para_parent is parent:
            self.cur += " " + piece
            return
        self.flush()
        prefix = "- " if (self.bullet_pending and self.bullet_parent is parent) else ""
        self.bullet_pending = False
        self.cur = prefix + piece
        self.para_parent = parent

    def block(self, text: str) -> None:
        """A line of its own: a heading, an image, a table row, a fallback label."""
        if text == self.prev:
            return
        self.prev = text
        self.flush()
        if text:
            self.lines.append(text)

    def bullet(self, node) -> None:
        self.flush()
        self.bullet_pending = True
        self.bullet_parent = node
        self.para_parent = None

    def text(self, max_chars: int) -> tuple[str, bool]:
        """The assembled lines, cut at a paragraph boundary, and whether text was left out."""
        out: list[str] = []
        total = 0
        truncated = False
        for line in self.lines:
            add = len(line) + (1 if out else 0)
            if out and total + add > max_chars:
                truncated = True
                break
            out.append(line)
            total += add
        body = "\n".join(out)
        if truncated:
            body = f"{body}\n{TRUNCATED}" if body else TRUNCATED
        return body, truncated


def _is_heading(node: dict, role: str) -> bool:
    if role == "AXHeading":
        return True
    for key in ("subrole", "role", "description"):
        v = node.get(key)
        if isinstance(v, str) and "heading" in L.fold(v):
            return True
    return False


def _heading_prefix(node: dict) -> str:
    """`# ` for a heading of unknown or first level, `## ` when the value names a deeper one."""
    level = 1
    v = node.get("value")
    if isinstance(v, int):
        level = v
    elif isinstance(v, str) and v.strip().isdigit():
        level = int(v.strip())
    return "## " if level > 1 else "# "


def _is_list_item(node: dict, parent: dict | None) -> bool:
    if node.get("role") == "AXListItem":
        return True
    return node.get("role") == "AXGroup" and (parent or {}).get("role") == "AXList"


def _row_text(node: dict) -> str:
    cells: list[str] = []
    for n in T.iter_nodes(node):
        if n is node or n.get("role") != "AXCell":
            continue
        v = T.clean(n.get("value")) or T.clean(n.get("title"))
        if v:
            cells.append(v)
    return " | ".join(cells) or T.clean(node.get("title"))


def _fallback(lines: _Lines, tree: dict, web_only: bool, has_web: bool, has_main: bool) -> None:
    """A page that is nothing but controls: their labels are the only text there is."""
    from .axtree import _with_regions
    for node, region in _with_regions(tree):
        if web_only and has_web and not node.get("in_web"):
            continue
        if has_main and region in _NAV:
            continue
        text = T.clean(node.get("title")) or T.clean(node.get("description"))
        if text:
            lines.block(text)


def _render(tree: dict, max_chars: int, web_only: bool) -> tuple[str, bool]:
    if not isinstance(tree, dict):
        return "", False
    nodes = list(T.iter_nodes(tree))
    has_web = any(n.get("in_web") or n.get("role") == "AXWebArea" for n in nodes)
    has_main = any(n.get("subrole") == "AXLandmarkMain" for n in nodes)
    lines = _Lines()
    stack = [(tree, None, "", False)]
    while stack:
        node, parent, region, in_web = stack.pop()
        if not isinstance(node, dict) or node.get("unread"):
            continue
        sub = node.get("subrole", "")
        if isinstance(sub, str) and sub.startswith("AXLandmark"):
            region = sub[len("AXLandmark"):].lower()
        role = node.get("role", "")
        inside = in_web or bool(node.get("in_web")) or role == "AXWebArea"
        if has_main and region in _NAV:
            continue
        if web_only and has_web and not inside:
            # Nothing here is page text, but the web area itself is somewhere below.
            for child in reversed(node.get("children") or ()):
                stack.append((child, node, region, inside))
            continue
        if _is_heading(node, role):
            title = T.clean(node.get("title")) or T.clean(node.get("description"))
            if title:
                lines.block(_heading_prefix(node) + title)
                continue
        elif role == "AXRow":
            row = _row_text(node)
            if row:
                lines.block(row)
            continue
        elif role == "AXImage":
            desc = T.clean(node.get("description"))
            if desc:
                lines.block(f"(image: {desc})")
            continue
        elif role == "AXLink":
            title = T.clean(node.get("title")) or T.clean(node.get("description"))
            if title:
                lines.inline(f"[{title}]", parent)
                continue
        elif role in ("AXStaticText", "AXCell"):
            text = T.clean(node.get("value")) or T.clean(node.get("title"))
            if text:
                lines.inline(text, parent)
            continue
        elif role in _CONTROLS:
            continue
        if _is_list_item(node, parent):
            lines.bullet(node)
            own = T.clean(node.get("value")) or T.clean(node.get("title"))
            if own:
                lines.inline(own, node)
        for child in reversed(node.get("children") or ()):
            stack.append((child, node, region, inside))
    lines.flush()
    if not lines.lines:
        _fallback(lines, tree, web_only, has_web, has_main)
    return lines.text(max_chars)


def text_of(tree: dict, max_chars: int = MAX_CHARS, web_only: bool = True) -> str:
    """The readable text of a window's tree, in reading order, cut at `max_chars`."""
    return _render(tree, max_chars, web_only)[0]


def read(reader, app: dict | None = None, max_chars: int = MAX_CHARS, max_nodes: int = 2500,
         budget_s: float = 2.0) -> dict:
    """The front app's (or `app`'s) page: title, url, text and how long it took. Never raises."""
    t0 = time.perf_counter()
    title, url, text, truncated = "", None, "", False
    try:
        from . import axtree
        axtree._read_below_the_fold()
        app = app or reader.front() or {}
        pid = app.get("pid")
        if pid:
            with axtree.whole_page():                  # to the end of the page, not only what is on screen
                info, _stats = reader.window(pid, Limits(max_nodes=max_nodes, budget_s=budget_s))
            info = info or {}
            title = str(info.get("title") or "")
            text, truncated = _render(info.get("tree") or {}, max_chars, True)
        try:
            from .context import front_url
            url = front_url(reader)
        except Exception:
            url = None
    except Exception:
        title, url, text, truncated = "", None, "", False
    return {"title": title, "url": url, "text": text, "chars": len(text),
            "truncated": truncated, "ms": round((time.perf_counter() - t0) * 1e3, 1)}


def selected(reader, app: dict | None = None) -> str:
    """The text the user has selected in the front app; "" when there is none or on error."""
    try:
        app = app or reader.front() or {}
        pid = app.get("pid")
        if not pid:
            return ""
        focused = reader.ax.attr_raw(reader.ax.app_element(pid), "AXFocusedUIElement")
        if focused is None:
            return ""
        text = reader.ax.attr(focused, "AXSelectedText")
    except Exception:
        return ""
    return text if isinstance(text, str) else ""


def _folded(text: str) -> tuple[str, list[int]]:
    """The folded text and, for every folded character, the index it came from.

    Folding can change the length (a ligature becomes two letters), so a position in the folded
    text cannot be used directly on the original: this map translates it back.
    """
    chars: list[str] = []
    origin: list[int] = []
    for i, ch in enumerate(text):
        for c in L.fold(ch):
            chars.append(c)
            origin.append(i)
    return "".join(chars), origin


def find(text: str, needle: str, around: int = 300) -> str:
    """The part of `text` around the first place the words of `needle` appear, or "".

    Matching folds accents and case away and accepts any punctuation or spacing between the
    words, so a caller can send a slice of the page instead of the whole page.
    """
    if not isinstance(text, str) or not isinstance(needle, str) or not text:
        return ""
    words = L.fold(needle).split()
    if not words:
        return ""
    folded, origin = _folded(text)
    pattern = r"\b" + r"\W+".join(re.escape(w) for w in words) + r"\b"
    m = re.search(pattern, folded)
    if m is None:
        return ""
    start = origin[m.start()]
    end = origin[m.end() - 1] + 1
    return text[max(0, start - around):end + around]
