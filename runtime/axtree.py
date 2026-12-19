"""Snapshot of the front app's accessibility (AX) tree, and its compact text form.

    snap = capture(reader)            # front app: window elements + menu items, each with an id
    print(snap.serialize())           # what a brain reads
    el = snap.get(12)                 # what the executor acts on (keeps the live AX handle)

The reading layer (bounded breadth-first walk, batched attribute reads, value parsing) is
OpenDive's `fastcu.mac` (MIT), vendored in vendor/opendive. The id assignment and the
text form are ours.

Text form, one element per line:

    app "Notas" window "Notas – 12 notas"
    #1 button "Nueva nota"
    #2 searchfield "Buscar" focused
    #3 row "Lista del súper | ayer"
    ...
    #40 menu "Archivo > Nueva nota" cmd+n

Text field *values* are never serialized (privacy: they may hold what the user typed);
secure fields are listed as `securefield` so a brain can avoid them.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

import yaml

from vendor.opendive.mac import tree as T
from vendor.opendive.mac.walk import Limits

from . import scope, surface
from . import target as command_target
from . import widget, widgetstate
from .binding import Binding
from .controls import (ACTIONABLE as ACTIONABLE, SELECTABLE_ROLES, STATE_WORDS, TEXT_ROLES,
                       has_value, is_on, kind_for, number_text, reports_enabled, reports_selected,
                       short_kind as short_kind)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_MODS = ((8, None), (1, "shift"), (2, "alt"), (4, "ctrl"))   # AXMenuItemCmdModifiers bits; bit 8 = no cmd


def is_secure_subrole(subrole: str) -> bool:
    """Whether an AX subrole is a field of credentials (data/safety.yaml: secure_subroles)."""
    return subrole in set(safety_rules().get("secure_subroles") or [])


def quote_field(text: str, limit: int | None = None) -> str:
    """One UI string as an escaped quoted token.

    App labels and window titles are untrusted data: a newline or quote in one must not break
    out of the line or look like an instruction of its own when a brain reads it.
    """
    s = str(text or "")
    if limit is not None:
        s = s[:limit]
    out: list[str] = []
    for ch in s:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append(f"\\x{ord(ch):02x}")
        else:
            out.append(ch)
    return "".join(out)


def untrusted_text(text: str, limit: int | None = None) -> str:
    """Escape a block of page or result text so it cannot close the data fence it sits in."""
    s = str(text or "")
    if limit is not None:
        s = s[:limit]
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    s = "".join(ch if ch in "\n\t" or ord(ch) >= 32 else "" for ch in s)
    return s.replace("\r\n", "\n").replace("\r", "\n")


@dataclass
class Element:
    id: int
    role: str                 # AX role
    kind: str                 # short name used in the text form
    label: str
    subrole: str = ""
    focused: bool = False
    enabled: bool = True
    secure: bool = False
    shortcut: str = ""        # menu items
    marked: bool = False      # menu items with a check mark
    frame: list | None = None
    handle: object = None     # live AXUIElement
    in_web: bool = False
    region: str = ""          # the page landmark it is in: main, banner, navigation, search, contentinfo ...
    offscreen: bool = False   # scrolled out of view: it has to be brought into view before it is touched
    seen: bool = False        # found by reading the pixels (runtime/vision.py), not the accessibility tree
    child_derived: bool = False  # label came from descendant text, not the element's own attributes
    value: str = ""           # what a text field holds (never a secure one)
    selected: bool = False    # a row of a list that is the selection
    leaves: str = ""          # a link of a page that goes to another site: that site's host (an ad, a share button)
    href: str = ""            # where a link of a page goes; used on this machine only, never written into a prompt
    value_range: str = ""     # the numeric range a slider or a stepper moves in, for the planner

    def line(self, values: bool = False) -> str:
        """values: the fuller form a planner reads (what a field holds, which row is selected).
        The plain form is what the local selector was trained on and stays as it is."""
        s = f'#{self.id} {self.kind} "{quote_field(self.label)}"'
        if values and self.value:
            s += f' = "{quote_field(self.value)}"'
        if values and self.value_range:
            s += f" range {self.value_range}"
        if values and self.value and widget.is_pick_only(self.kind):
            s += " pick"
        if self.shortcut:
            s += f" {self.shortcut}"
        if self.marked:
            s += " checked"
        if values and self.leaves:
            s += f" -> {self.leaves}"
        if values and self.kind in ("row", "cell"):
            # Every cell of the list that has the keyboard says it is focused; what tells the
            # rows apart is which one is selected.
            if self.selected:
                s += " selected"
        elif values and self.selected and self.kind in STATE_WORDS:
            # The tab that is showing, the radio button that is chosen, the box that is ticked:
            # without it, whoever pressed one cannot see that it took.
            s += " " + STATE_WORDS[self.kind] + (" focused" if self.focused else "")
        elif self.focused:
            s += " focused"
        if not self.enabled:
            s += " disabled"
        return s


@dataclass
class Snapshot:
    app: dict                                  # {"name", "bundle_id", "pid", ...}
    window: str = ""
    elements: list[Element] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)      # visible static text, for context only
    stats: dict = field(default_factory=dict)
    taken: float = 0.0
    dialog: str = ""                           # "sheet" or "dialog" when one is open and waiting for an answer
    context_menu: bool = False                 # an element's own menu is open; its items are the `menuitem` elements
    scope: str = ""                            # what alone was read because it is on top: "sheet" or "context menu"
    binding: Binding | None = field(default=None, repr=False)

    def get(self, eid: int) -> Element | None:
        return self._by_id.get(eid)

    def __post_init__(self):
        self._by_id = {e.id: e for e in self.elements}

    def add(self, elements: list) -> None:
        """More elements for this snapshot (what was read from the window's pixels)."""
        self.elements.extend(elements)
        self._by_id.update({e.id: e for e in elements})

    @staticmethod
    def _private_line(e: "Element") -> str:
        """One element line with no user content: links, buttons, rows and cells keep the id,
        kind and state flags a brain needs to pick them, but drop their text because that text
        can be a note title, a file name, a mail subject or a project name."""
        s = f"#{e.id} {e.kind}"
        if e.shortcut:
            s += f" {e.shortcut}"
        if e.marked:
            s += " checked"
        if e.focused:
            s += " focused"
        if not e.enabled:
            s += " disabled"
        return s

    def serialize(self, max_elements: int = 220, max_menu: int = 120, max_texts: int = 25,
                  private: bool = False, values: bool = False, menu_shortcuts_only: bool = False) -> str:
        """private=True is the form a cloud brain gets: no visible text of the window, no
        elements read from the pixels, and rows, cells, links and buttons (file names, note
        titles, mail subjects, project names: the user's content) listed without their text.
        Safe control labels (text fields, checkboxes, menu items with a shortcut) are kept. Of
        the menus, only items with a keyboard shortcut: history, bookmarks, recent files and
        window lists have none."""
        head = f'app "{quote_field(self.app.get("name", ""))}"'
        if self.window and not private:
            head += f' window "{quote_field(self.window)}"'
        # private (what a cloud model is given): never what was read from the pixels, which is content
        win = [e for e in self.elements if e.kind != "menu" and not (private and e.seen)]
        # The items of an open context menu are what the next action is about: first, so a long
        # window cannot push them out of the list.
        win = ([e for e in win if e.kind == "menuitem"] + [e for e in win if e.kind != "menuitem"])[:max_elements]
        menu = [e for e in self.elements if e.kind == "menu" and (e.shortcut or not (private or menu_shortcuts_only))][:max_menu]
        lines = [head]
        content_kinds = ("row", "cell", "icon", "link", "button", "menuitem", "column", "table", "outline",
                         "list", "browser", "grid")
        for e in win:
            if private and (e.kind in content_kinds or e.child_derived):
                lines.append(self._private_line(e))
            else:
                lines.append(e.line(values=values and not private))
        if self.texts and not private:
            lines.append("text: " + " | ".join(quote_field(t) for t in self.texts[:max_texts]))
        lines += [e.line() for e in menu]
        return "\n".join(lines)


_MARKS = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"))


def plain(text) -> str:
    """Text without the invisible marks some apps put between characters (a calculator shows
    "6912" as six characters with direction marks in between: nothing would ever match it)."""
    return T.clean(text.translate(_MARKS)) if isinstance(text, str) else ""


def _host(url) -> str:
    """The site of an address, without "www.": "" when it is not a web address."""
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return ""
    host = url.split("://", 1)[1].split("/", 1)[0].split("?", 1)[0].split("@")[-1].split(":")[0].lower()
    return host[4:] if host.startswith("www.") else host


def _site(host: str) -> str:
    """The last two labels of a host: a rough "same site" (music.youtube.com and youtube.com)."""
    return ".".join(host.split(".")[-2:])


def _leaves(url, page_host: str) -> str:
    """The host a link goes to when that is another site than the page's, else ""."""
    host = _host(url)
    if not host or not page_host or _site(host) == _site(page_host):
        return ""
    return host


def _label(node: dict) -> str:
    for k in ("title", "description", "placeholder", "help"):
        v = plain(node.get(k))
        if v:
            return v[:80]
    return ""


def _descendant_text(node: dict, limit: int = 4) -> str:
    parts = []
    for n in T.iter_nodes(node):
        if n is node or is_secure_subrole(n.get("subrole", "")):
            continue
        # A text, or a field inside a row (in a list of files the name is one: it can be edited)
        v = plain(n.get("value")) if n.get("role") in ("AXStaticText", "AXTextField") and isinstance(n.get("value"), str) else ""
        v = v or plain(n.get("title")) or plain(n.get("description"))
        if v and v not in parts:
            parts.append(v[:60])
            if len(parts) >= limit:
                break
    return " | ".join(parts)


def _shortcut(node: dict) -> str:
    ch = node.get("cmd_char")
    if not isinstance(ch, str) or not ch.strip():
        return ""
    mods = node.get("cmd_modifiers") or 0
    try:
        mods = int(mods)
    except (TypeError, ValueError):
        mods = 0
    parts = [] if mods & 8 else ["cmd"]
    parts += [name for bit, name in _MODS[1:] if mods & bit]
    return "+".join(parts + [ch.lower()])


def _with_regions(tree: dict):
    """Pre-order walk yielding (node, landmark): the nearest enclosing page landmark
    (AXLandmarkMain -> "main", AXLandmarkBanner -> "banner", ...), "" outside any."""
    stack = [(tree, "")]
    while stack:
        node, region = stack.pop()
        if not isinstance(node, dict) or node.get("unread"):
            continue
        sub = node.get("subrole", "")
        if isinstance(sub, str) and sub.startswith("AXLandmark"):
            region = sub[len("AXLandmark"):].lower()
        yield node, region
        for c in reversed(node.get("children") or ()):
            stack.append((c, region))


# The menu bar of the app in front, kept for a moment: reading it costs 40 to 85 ms (measured on
# Finder, Chrome and iTerm2) and it is read when speech starts and again, a second or two later,
# for the decision. It is thrown away as soon as Freefall acts (an action can enable, disable or tick
# an item), when the app or its window changes, and after MENU_KEEP_S in any case.
MENU_KEEP_S = 4.0
_MENU: dict = {}


# The menu a secondary click shows hangs from the element it was asked of, and the walk of the
# window does not go into it. The executor says which element that was, and every read of the
# screen lists the menu's items for as long as it is open.
_CONTEXT: dict = {}
CONTEXT_ITEMS = 60          # of the menu, and of all its submenus together
CONTEXT_SUB_ITEMS = 12      # of one submenu ("Open With" can list every app)
WINDOW_UNDER_A_MENU_NODES = 1   # the window node itself: its title and whether it is a dialog


def note_context_menu(owner) -> None:
    """`owner` is the live element an open menu hangs from."""
    _CONTEXT["owner"] = owner


def forget_context_menu() -> None:
    _CONTEXT.clear()


def is_context_menu_noted() -> bool:
    """Whether the executor said a context menu was opened, and it was not yet seen closed."""
    return "owner" in _CONTEXT


def open_menu(ax, owner):
    """The menu that is open under `owner`, or None."""
    if owner is None:
        return None
    for kid in ax.attr_raw(owner, "AXChildren") or ():
        if ax.attr(kid, "AXRole") == "AXMenu":
            return kid
    return None


def _context_items(reader) -> list[tuple]:
    """(path, handle, enabled, marked) for each item of the open context menu; [] and nothing
    kept when it is no longer open. One level of submenus is read: "Open With > Preview"."""
    owner = _CONTEXT.get("owner")
    if owner is None:
        return []
    ax = reader.ax
    try:
        menu = open_menu(ax, owner)
    except Exception:  # noqa: BLE001  the element is gone with its app
        menu = None
    if menu is None:
        _CONTEXT.clear()
        return []
    out: list[tuple] = []

    def read(menu, path: tuple, limit: int, deeper: bool) -> None:
        taken = 0
        for item in ax.attr_raw(menu, "AXChildren") or ():
            if len(out) >= CONTEXT_ITEMS or taken >= limit:
                return
            raw = ax.attrs(item, ("AXRole", "AXTitle", "AXEnabled", "AXMenuItemMarkChar")) or {}
            title = T.clean(raw.get("AXTitle"))
            if raw.get("AXRole") != "AXMenuItem" or not title:
                continue                                # a separator
            primary = ax.attr_raw(item, "AXMenuItemPrimaryUIElement")
            if primary is not None and primary != item:
                continue                                # the variant a held key shows in its place
            sub = open_menu(ax, item) if deeper else None
            if sub is not None:
                read(sub, path + (title,), CONTEXT_SUB_ITEMS, False)
                continue
            out.append((path + (title,), item, reports_enabled(raw.get("AXEnabled")),
                        bool(str(raw.get("AXMenuItemMarkChar") or "").strip())))
            taken += 1

    try:
        read(menu, (), CONTEXT_ITEMS, True)
    except Exception:  # noqa: BLE001  it closed while it was being read
        return []
    return out


def forget_menus() -> None:
    """Forget what was read before Freefall acted: the menus now, and any kept read of a window
    (runtime/reuse.py) through the count of actions it was read under."""
    _MENU.clear()
    _ACTIONS[0] += 1


# How many times Freefall has acted (each time forget_menus was called). A read kept to be reused is
# good only while this count is the one it was read under: an action can change a window
# without its app saying so.
_ACTIONS = [0]


def actions_count() -> int:
    """How many times Freefall has acted so far, to tell whether a read predates an action."""
    return _ACTIONS[0]


def _menus(reader, pid: int, window: str, clock=time.monotonic) -> tuple[list, dict]:
    kept = _MENU.get("kept")
    if kept is not None and kept[0] == (pid, window) and clock() - kept[1] < MENU_KEEP_S:
        return kept[2], {**kept[3], "kept": True}
    mtree, mstats = reader.menu_tree(pid, Limits(max_nodes=900, budget_s=1.0, max_children=60))
    flat: list = []
    if mtree:
        _flatten_menu(mtree, (), flat)
    _MENU["kept"] = ((pid, window), clock(), flat, mstats)
    return flat, mstats


def _flatten_menu(node: dict, path: tuple, out: list) -> None:
    for c in node.get("children") or ():
        if not isinstance(c, dict) or c.get("unread"):
            continue
        title = T.clean(c.get("title"))
        role = c.get("role", "")
        kids = c.get("children")
        if role == "AXMenuItem" and title and not kids:
            out.append((path + (title,), c))
        else:
            _flatten_menu(c, path + ((title,) if title and role in ("AXMenuBarItem", "AXMenuItem") else ()), out)


def set_ax_flags(reader, app: dict) -> None:
    """Ask Electron / Chromium apps to expose their web content (data/safety.yaml: ax_flags)."""
    for flag, who in (safety_rules().get("ax_flags") or {}).items():
        if who == "*" or app.get("bundle_id") in (who or []):
            try:
                reader.set_app_flag(app["pid"], flag, True)
            except Exception:
                pass


def capture(reader, app: dict | None = None, menus: bool = True, max_nodes: int = 1500,
            budget_s: float = 1.5, max_offscreen: int = 150) -> Snapshot:
    """Read the front app (or `app`) into a Snapshot with element ids."""
    t0 = time.perf_counter()
    reader.keep_handles = True
    _read_below_the_fold()
    app = app or reader.front() or {}
    if not app.get("pid"):
        return Snapshot(app=app, taken=time.time(), stats={"error": "no front app"})

    set_ax_flags(reader, app)
    context = _context_items(reader) if _CONTEXT else []
    # While a context menu is open it is all there is to act on: of its window only the title is read.
    nodes = WINDOW_UNDER_A_MENU_NODES if context else max_nodes
    info, wstats = reader.window(app["pid"], Limits(max_nodes=nodes, budget_s=budget_s))
    window = _window_read(info.get("tree") or {}, max_offscreen)
    elements = window.elements + _context_elements(context, len(window.elements) + 1)

    mstats = {}
    if menus and not context:
        menu, mstats = menu_elements(reader, app["pid"], info.get("title") or "", len(elements) + 1)
        elements += menu

    on_top = scope.CONTEXT_MENU if context else wstats.get("scope", "")
    return Snapshot(app=app, window=info.get("title") or "", elements=elements, texts=window.texts, taken=time.time(),
                    dialog=window.dialog, context_menu=bool(context), scope=on_top,
                    binding=Binding.capture(info.get("tree") or {}),
                    stats={"window": wstats, "menu": mstats, "ms": round((time.perf_counter() - t0) * 1e3, 1)})


@dataclass
class _WindowRead:
    elements: list[Element] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)
    dialog: str = ""
    page_host: str = ""
    hidden_count: int = 0
    surface: Element | None = None
    page_area: float = 0.0


def _window_read(tree: dict, max_offscreen: int) -> _WindowRead:
    """The elements, visible texts and open dialog of a window's tree."""
    secure = set(safety_rules().get("secure_subroles") or [])
    read = _WindowRead()
    seen_labels: set = set()
    row_labels: dict[int, str] = {}
    for node, region in _with_regions(tree):
        role, sub = node.get("role", ""), node.get("subrole", "")
        _note_page_and_dialog(read, node)
        # What is scrolled out of view (the rest of a sidebar, the links below the fold) is still
        # something the user can ask for. The walk does not read below such a node, so only the
        # ones that carry their own name are kept, up to `max_offscreen`, marked as out of view.
        hidden = bool(node.get("offscreen"))
        if hidden and (role == "AXStaticText" or read.hidden_count >= max_offscreen):
            continue
        if role == "AXStaticText":
            v = plain(node.get("value")) or plain(node.get("title"))
            if v and v not in seen_labels and len(read.texts) < 60:
                read.texts.append(v[:80])
                seen_labels.add(v)
            continue
        if read.surface is None and surface.is_surface(node, _label(node)):
            read.surface = Element(id=0, role=role, kind=surface.SURFACE_KIND, label=surface.surface_label(node["frame"]),
                                   frame=node.get("frame"), handle=node.get(T.HANDLE), in_web=True, region=region)
            continue
        element = _element(node, region, read, sub in secure)
        if element is None:
            continue
        if role == "AXRow":
            _record_single_cell(node, element.label, row_labels)
        if role == "AXCell" and not element.selected and row_labels.get(id(node)) == element.label:
            continue

        read.elements.append(element)
        read.hidden_count += hidden
    if read.surface is not None and not surface.fills_its_page(read.surface.frame, read.page_area):
        read.surface = None                  # a picture on a page, however large: the page is worked on by its names
    if read.surface is not None:
        # First, so that its id stays the same while the tools around it come and go.
        read.elements.insert(0, read.surface)
        for index, element in enumerate(read.elements):
            element.id = index + 1
    return read


def _note_page_and_dialog(read: _WindowRead, node: dict) -> None:
    role, sub = node.get("role", ""), node.get("subrole", "")
    if role == "AXWebArea" and not read.page_host:
        read.page_host = _host(node.get("url"))
    if role == "AXWebArea" and node.get("frame"):
        read.page_area = max(read.page_area, float(node["frame"][2]) * float(node["frame"][3]))
    if role == "AXSheet":
        read.dialog = "sheet"
    elif role == "AXWindow" and sub in ("AXDialog", "AXSystemDialog") and not read.dialog:
        read.dialog = "dialog"


# Controls a brain may name by the text inside them (a row of files: name, date, size) when they
# carry no label of their own: a Finder icon-view item and a table's column header included.
_NAMED_BY_CONTENT = ("AXRow", "AXCell", "AXButton", "AXLink", "AXRadioButton", "AXCheckBox",
                     "AXImage", "AXIcon", "AXColumn")
# How much of what a control holds the planner is shown: enough to tell one value from another.
VALUE_LIMIT = 80


def _record_single_cell(row: dict, label: str, row_labels: dict[int, str]) -> None:
    cells = [child for child in row.get("children") or () if isinstance(child, dict) and child.get("role") == "AXCell"]
    if len(cells) == 1:
        row_labels[id(cells[0])] = label


def _shown_value(node: dict, role: str, is_secure: bool) -> str:
    """What a control holds, for the planner: a field's text, a slider's or a stepper's number.
    A secure field's contents are never read."""
    if is_secure or not has_value(role):
        return ""
    raw = node.get("value")
    if isinstance(raw, str):
        return plain(raw)[:VALUE_LIMIT]
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return number_text(raw)
    return ""


def _element(node: dict, region: str, read: _WindowRead, is_secure: bool) -> Element | None:
    """The element a node is, numbered after what `read` already holds; None for what has no use."""
    role, sub = node.get("role", ""), node.get("subrole", "")
    kind = kind_for(role, sub, bool(node.get("in_web")))
    if kind is None:
        return None
    label = _label(node)
    child_derived = False
    if not label and role in _NAMED_BY_CONTENT:
        label = _descendant_text(node)
        child_derived = bool(label)
    if not label and role not in TEXT_ROLES:
        return None                                     # nothing a brain could refer to
    web_link = role == "AXLink" and bool(node.get("in_web"))
    return Element(
        id=len(read.elements) + 1, role=role, kind="securefield" if is_secure else kind, label=label,
        subrole=sub, focused=bool(node.get("focused")), enabled=reports_enabled(node.get("enabled")),
        secure=is_secure, frame=node.get("frame"), handle=node.get(T.HANDLE), in_web=bool(node.get("in_web")),
        region=region, offscreen=bool(node.get("offscreen")), child_derived=child_derived,
        selected=bool(node.get("selected")) or is_on(role, node.get("value")),
        leaves=_leaves(node.get("url"), read.page_host) if web_link else "",
        href=str(node.get("url") or "") if web_link and isinstance(node.get("url"), str) else "",
        value=_shown_value(node, role, is_secure),
        value_range=widgetstate.value_range(role, node.get("minimum"), node.get("maximum")))


def _context_elements(context: list[tuple], first_id: int) -> list[Element]:
    """The items of an open context menu, numbered from `first_id`."""
    return [Element(id=first_id + index, role="AXMenuItem", kind="menuitem", label=" > ".join(path),
                    enabled=enabled, marked=marked, handle=handle, region="context")
            for index, (path, handle, enabled, marked) in enumerate(context)]


def menu_elements(reader, pid: int, window: str, first_id: int) -> tuple[list[Element], dict]:
    """The items of the app's menu bar, numbered from `first_id`, and the stats of their read.

    Args:
        reader: The accessibility reader.
        pid: The app whose menus are read (kept for MENU_KEEP_S).
        window: The title of its window, part of what keeps the menus.
        first_id: The id of the first item.
    """
    flat, mstats = _menus(reader, pid, window)
    items = [(path, node) for path, node in flat if not (path and path[0] == "Apple")]
    return [Element(id=first_id + index, role="AXMenuItem", kind="menu", label=" > ".join(path),
                    enabled=reports_enabled(node.get("enabled")), shortcut=_shortcut(node),
                    marked=bool(str(node.get("mark_char") or "").strip()), handle=node.get(T.HANDLE))
            for index, (path, node) in enumerate(items)], mstats


def _visit_below_fold(node: dict, raw: dict, depth: int, state):
    """The vendored walk stops at whatever is scrolled out of view, which for a page means its
    whole lower part: the footer, the rest of a sidebar, the results below the first screen.
    Inside a page this visit keeps going, marking what it finds as out of view, so that a link
    down there can be asked for (the executor scrolls it into view before touching it). Outside
    pages the walk is unchanged: a native window's hidden rows are not read."""
    from vendor.opendive.mac import walk as W
    state = state or {}
    descend, child = W.window_visit(node, raw, depth, state)
    if state.get("below"):
        node["offscreen"] = True
        return descend, ({**child, "below": True} if isinstance(child, dict) else child)
    if node.get("offscreen") and state.get("in_web"):
        role = node.get("role", "")
        if role in W.NO_DESCEND or (role in W.LABEL_BEARING and (T.clean(node.get("title")) or T.clean(node.get("description")))):
            return False, state
        return True, {"clip": None, "in_web": True, "below": True}
    return descend, child


# How many nodes that are scrolled out of view one reading follows into. A long article scrolled
# to its end has thousands of them above what is on screen: read without a limit, they used up the
# whole reading and the agent was blind to the very part of the page the user was looking at.
OUT_OF_VIEW_NODES = 350

_WHOLE = [False]


class whole_page:
    """While this is open, a reading follows everything that is out of view too: what reads a
    page to its end (runtime/pagetext.py) needs all of its text, not only what is on screen.
    Texts are safe to ask for anywhere; names are still asked only of what is on screen."""

    def __enter__(self):
        self.before, _WHOLE[0] = _WHOLE[0], True
        return self

    def __exit__(self, *exc):
        _WHOLE[0] = self.before
        return False


def is_reading_whole_page() -> bool:
    """Whether reads follow everything that is out of view (inside `whole_page`)."""
    return _WHOLE[0]


# The attributes for which an app works out a name from what an element contains. In a page,
# asking them of something scrolled out of view can crash the browser's page process (found on
# Safari, 17 Dec 2026: the title of a link around an image that had not loaded yet, on a
# Wikipedia article; the tab was replaced by "a problem repeatedly occurred"). So inside a page
# they are asked only of what is on screen; what is out of view is known by its text instead.
NAMING = ("AXTitle", "AXDescription", "AXHelp")


class _CarefulBackend:
    """The reader's backend, with one difference: an element of a page is read in two steps,
    first what is safe everywhere (role, place, value, children), then its name, and the name
    only when the element is on screen. `web` maps an element about to be read to (the visible
    area around it, whether it is under something out of view); _walk_window fills it.
    `probed` holds what was already read of an element, given back once instead of a second read."""

    def __init__(self, ax, web: dict, probed: dict) -> None:
        self.ax, self.web, self.probed = ax, web, probed

    def __getattr__(self, name):
        return getattr(self.ax, name)

    def attrs(self, el, names) -> dict:
        kept = self.probed.pop(id(el), None)
        if kept is not None:
            return kept
        ctx = self.web.pop(id(el), None)
        if ctx is None:
            return self.ax.attrs(el, names)
        clip, below = ctx
        raw = self.ax.attrs(el, [n for n in names if n not in NAMING]) or {}
        if below or not raw or raw.get("AXRole") == "AXStaticText":
            return raw                                 # a text is its value: it has no other name
        frame = T.frame_of(raw)
        if not T.has_area(frame) or (clip and not T.overlaps(frame, clip)):
            return raw
        named = self.ax.attrs(el, [n for n in names if n in NAMING]) or {}
        raw.update(named)
        return raw


# What the walk asks of every element of a window, in one call.
_WINDOW_ATTRS = T.ELEMENT_ATTRS + (("AXMinValue", "minimum"), ("AXMaxValue", "maximum"))
_WINDOW_EXTRA = T.ELEMENT_EXTRA + ("AXSelected", "AXSelectedChildren")
_WINDOW_NAMES = tuple(name for name, _ in _WINDOW_ATTRS) + _WINDOW_EXTRA


def _walk_window(backend, window, limits=None, clock=time.perf_counter, keep_handles: bool = False):
    from vendor.opendive.mac import walk as W
    limits = limits or W.Limits(max_nodes=2500, budget_s=3.0)
    hidden = [0]
    web: dict = {}                    # id(element) -> (clip, below), for the children of page nodes
    probed: dict = {}                 # id(element) -> its attributes, read to know what is on top
    last: list = [None]               # the page context of the node being visited, for its children
    root: list = [None]
    scoped: list = [""]
    announced: set[object] = set()              # selection handles containers named in AXSelectedChildren
    careful = _CarefulBackend(backend, web, probed)

    def visit(node: dict, raw: dict, depth: int, state):
        if depth == 0:
            root[0] = node
        descend, child = _visit_below_fold(node, raw, depth, state)
        if reports_selected(raw.get("AXSelected")) and node.get("role") in SELECTABLE_ROLES:
            node["selected"] = True
        widgetstate.mark_announced_selection(node, raw, announced)
        last[0] = (child.get("clip"), bool(child.get("below"))) if isinstance(child, dict) and child.get("in_web") else None
        if node.get("offscreen"):
            hidden[0] += 1
            if hidden[0] > OUT_OF_VIEW_NODES and not _WHOLE[0]:
                return False, child                # known to be there, not looked into
        return descend, child

    def children_of(node: dict, raw: dict):
        kids = W.window_children(node, raw)
        if node is root[0] and isinstance(kids, (list, tuple)):
            kids, scoped[0] = _top_of_window(careful, kids[:limits.max_children], probed, kids)
        ctx, last[0] = last[0], None
        if ctx is not None and isinstance(kids, (list, tuple)):
            for k in kids:
                web[id(k)] = ctx
        return kids

    tree, stats = W.walk(careful, window, attr_pairs=_WINDOW_ATTRS, extra_names=_WINDOW_EXTRA, limits=limits,
                         visit=visit, children_of=children_of, state={"clip": None, "in_web": False},
                         clock=clock, keep_handles=keep_handles)
    if scoped[0]:
        stats["scope"] = scoped[0]
    return tree, stats


def _top_of_window(backend, kids: list, probed: dict, every_kid: list) -> tuple[list, str]:
    """The children of a window to walk: its sheet alone when one is attached, else all of them.

    Each child is read here with what the walk asks of it, and that read is kept in `probed` for
    the walk to take instead of asking again, so knowing what is on top costs no extra call.
    """
    attributes = [_probe(backend, kid) for kid in kids]
    on_top = scope.surface_on_top([None if read is None else read.get("AXRole") for read in attributes])
    if on_top is not None:
        probed[id(kids[on_top])] = attributes[on_top]
        return [kids[on_top]], scope.SHEET

    for kid, read in zip(kids, attributes):
        if read is not None:
            probed[id(kid)] = read
    return every_kid, ""


def _probe(backend, kid) -> dict | None:
    """What the walk would read of one child of the window; None when it cannot be read."""
    try:
        return backend.attrs(kid, _WINDOW_NAMES) or {}
    except Exception:  # noqa: BLE001  the walk asks it again and keeps what it can, as for any element
        return None


def _read_below_the_fold() -> None:
    """Make the vendored reader use the walk above. Its file stays as it was published; only
    the function its `window()` calls is replaced, once, here."""
    from vendor.opendive.mac import ax as AX
    AX.walk_window = _walk_window


_SAFETY: dict | None = None


def safety_rules() -> dict:
    """data/safety.yaml, read once."""
    global _SAFETY
    if _SAFETY is None:
        with open(os.path.join(ROOT, "data", "safety.yaml"), encoding="utf-8") as f:
            _SAFETY = yaml.safe_load(f) or {}
    return _SAFETY


def _front_pid_by_windows() -> int | None:
    """The app that owns the topmost ordinary window on screen. Unlike what the workspace says,
    this is true at the moment it is asked, from any thread."""
    try:
        import Quartz as Q
        wins = Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements,
                                            Q.kCGNullWindowID) or []
        me = os.getpid()
        for w in wins:
            b = w.get("kCGWindowBounds") or {}
            if (w.get("kCGWindowLayer") == 0 and w.get("kCGWindowOwnerPID") != me and (w.get("kCGWindowAlpha") or 0) > 0
                    and (b.get("Width") or 0) >= 80 and (b.get("Height") or 0) >= 60):
                return int(w["kCGWindowOwnerPID"])
    except Exception:  # noqa: BLE001
        pass
    return None


class _MainWindowBackend:
    """The reader's backend, with two differences: in a browser, a bubble that takes the keyboard
    (Chrome's "sign in to this site with Google", seen live on 17 Dec 2026: a window of unknown
    kind with two buttons) is not the window to read. The page is in the app's main window. And
    while a command has a target pinned, its window is the one to read, in front or not."""

    def __init__(self, ax, is_browser) -> None:
        self.ax, self.is_browser = ax, is_browser

    def __getattr__(self, name):
        return getattr(self.ax, name)

    def attr_raw(self, el, name):
        if name == "AXFocusedWindow":
            pinned = command_target.current()
            if pinned is not None and pinned.window is not None:
                try:
                    if self.ax.pid_of(el) == pinned.pid:
                        return pinned.window
                except Exception:  # noqa: BLE001  an element whose app cannot be asked is read as usual
                    pass
        win = self.ax.attr_raw(el, name)
        if name != "AXFocusedWindow" or win is None:
            return win
        try:
            if self.ax.attr(win, "AXSubrole") != "AXUnknown" or not self.is_browser(self.ax.pid_of(el)):
                return win
            main = self.ax.attr_raw(el, "AXMainWindow")
            if main is not None and self.ax.attr(main, "AXSubrole") == "AXStandardWindow":
                return main
        except Exception:  # noqa: BLE001
            pass
        return win


def make_reader():
    """The vendored reader, with one thing made sturdier: which app is in front. The workspace's
    answer is only kept up to date by the main thread's run loop, so asked from another thread
    while the main one waits, it stays at whatever was in front before (found live: TextEdit
    "did not come to the front" for eight seconds while it was in front)."""
    import threading
    from vendor.opendive.mac.ax import MacReader

    class Reader(MacReader):
        def front(self):
            answered = command_target.pinned_front(self)
            if answered is not None:
                return answered
            return self.actual_front()

        def actual_front(self):
            """The app the system has in front, whatever target a command pinned."""
            if threading.current_thread() is threading.main_thread():
                return super().front()
            el = self.ax.attr_raw(self.ax.systemwide, "AXFocusedApplication")
            pid = self.ax.pid_of(el) if el is not None else None
            via = "ax"
            if not pid or int(pid) == os.getpid():
                pid, via = _front_pid_by_windows(), "windows"
            if not pid:
                return super().front()
            rec = self.app_by_pid(pid) or {"name": "", "bundle_id": "", "pid": pid, "regular": True, "path": ""}
            rec["via"] = via
            return rec

    reader = Reader(message_timeout=1.0)

    def is_browser(pid) -> bool:
        from .fast import config
        return ((reader.app_by_pid(pid) or {}).get("bundle_id") or "") in (config().get("browser_bundles") or [])

    reader.ax = _MainWindowBackend(reader.ax, is_browser)
    return reader


if __name__ == "__main__":      # python -m runtime.axtree [seconds to wait before reading]
    import sys
    if len(sys.argv) > 1:
        time.sleep(float(sys.argv[1]))
    r = make_reader()
    if not r.trusted():
        r.prompt_trust()
        raise SystemExit("Accessibility permission is missing for this terminal.")
    snap = capture(r)
    print(snap.serialize())
    print(f"\n[{len(snap.elements)} elements, {snap.stats['ms']} ms]", file=sys.stderr)
