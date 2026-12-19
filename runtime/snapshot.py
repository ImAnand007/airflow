from __future__ import annotations

from dataclasses import dataclass, field

from .binding import Binding
from .controls import STATE_WORDS
from .widget import is_pick_only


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
        if values and self.value and is_pick_only(self.kind):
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
        """The element with this id, or None."""
        return self._by_id.get(eid)

    def __post_init__(self) -> None:
        self._by_id = {e.id: e for e in self.elements}

    def add(self, elements: list[Element]) -> None:
        """More elements for this snapshot (what was read from the window's pixels)."""
        self.elements.extend(elements)
        self._by_id.update({e.id: e for e in elements})

    @staticmethod
    def _private_line(e: Element) -> str:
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
        menu = [e for e in self.elements
                if e.kind == "menu" and (e.shortcut or not (private or menu_shortcuts_only))][:max_menu]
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
