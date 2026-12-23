from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field, replace

from .binding import Binding
from .controls import STATE_WORDS, TEXT_ROLES
from .items.leftover import not_said
from .items.names import without_identifier
from .placed import Mark, mark_lines
from .quoting import quote_field as quote_field
from .widget import is_pick_only

# How much of what a control holds the planner is shown: enough to tell one value from another.
VALUE_LIMIT = 80
NO_WINDOW = "no window"                      # how the reader begins the error of an app with none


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
    has_lossy_value: bool = False  # a native AXTextArea display value lost raw text
    selected: bool = False    # a row of a list that is the selection
    leaves: str = ""          # a link of a page that goes to another site: that site's host (an ad, a share button)
    href: str = ""            # where a link of a page goes; used on this machine only, never written into a prompt
    value_range: str = ""     # the numeric range a slider or a stepper moves in, for the planner
    place: tuple[int, int] | None = field(default=None, compare=False)   # its middle by the rulers, when no name tells it
    item: str = field(default="", compare=False)   # words of the row, card or message it is in, when others share its name

    def line(self, values: bool = False) -> str:
        """values: the fuller form a planner reads (what a field holds, which row is selected).
        The plain form is what the local selector was trained on and stays as it is."""
        s = f"#{self.id} {self.named(is_told_apart=values)}"
        values = values and not self.secure
        if values and self.value and self.kind != "icon":      # an item of a column is named by the text it holds
            s += f' = "{quote_field(self.value)}"'
        if values and self.value_range:
            s += f" range {quote_field(self.value_range)}"
        if values and self.value and is_pick_only(self.kind):
            s += " pick"
        if self.shortcut:
            s += f" {quote_field(self.shortcut)}"
        if self.marked:
            s += " checked"
        if values and self.place:
            s += f" at x {self.place[0]} y {self.place[1]}"
        if values and self.leaves:
            s += f" -> {quote_field(self.leaves)}"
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

    def named(self, is_told_apart: bool = True) -> str:
        """The kind and the name of the element, and the item it is in when others share that name."""
        if not self.item or not is_told_apart:
            return f'{self.kind} "{quote_field(self.label)}"'

        return f'{self.kind} "{quote_field(without_identifier(self.label))}" in "{quote_field(self.item)}"'

    def is_unnamed(self) -> bool:
        """Whether the element is known only by its place: it has no name, and holds nothing that is shown."""
        return self.place is not None and not self.label and not self.value and self.role not in TEXT_ROLES


PAGE_MENU_LIMIT = 40
_CONTENT_KINDS = ("row", "cell", "icon", "link", "button", "menuitem", "column", "table", "outline",
                  "list", "browser", "grid")


def has_name_of_its_own(element: Element) -> bool:
    """Whether the element carries a name of its own, not read from its content or its pixels."""
    return bool(element.label.strip()) and not element.child_derived and not element.seen


def _is_inside(frame: list, area: tuple[float, ...]) -> bool:
    x, y, width, height = frame
    left, top, area_width, area_height = area

    return x >= left and y >= top and x + width <= left + area_width and y + height <= top + area_height


@dataclass(frozen=True)
class Projection:
    private: bool = False
    values: bool = False
    max_elements: int = 220
    max_menu: int = 120
    max_texts: int = 25
    menu_shortcuts_only: bool = False
    pictured: tuple[float, ...] | None = None   # the frame of the surface an attached picture shows
    named_menu: frozenset[int] = frozenset()    # the ids of the menu items the request names

    @property
    def shows_values(self) -> bool:
        """Whether values, ranges, link targets and the selected row are part of the line."""
        return self.values and not self.private

    def for_snapshot(self, snapshot: Snapshot) -> Projection:
        """Narrow this projection for the screen in front: with a page open, or in a browser with none,
        only the menu items that carry a shortcut, because the rest (history, bookmarks, window lists)
        are a third of the prompt."""
        from .surface import is_web_document

        if self.values and is_web_document(snapshot):
            return replace(self, max_menu=PAGE_MENU_LIMIT, menu_shortcuts_only=True)
        return self

    def window(self, elements: list[Element]) -> list[Element]:
        """The window's elements a planner reads: context-menu items first, within the element limit."""
        items, rest = [], []
        for element in elements:
            if self.is_skipped(element) or self.shows_the_picture(element):
                continue
            if element.kind == "menuitem":
                items.append(element)
            elif len(rest) < self.max_elements or self.max_elements < 0:
                rest.append(element)

        readable = items + rest
        return readable if self.max_elements < 0 else readable[:self.max_elements]

    def is_skipped(self, element: Element) -> bool:
        """Whether this element is never part of the window list."""
        is_withheld = self.private and element.seen or not self.shows_values and element.is_unnamed()
        return element.kind == "menu" or is_withheld

    def shows_the_picture(self, element: Element) -> bool:
        """Whether an attached picture already shows this element, which has no name of its own.
        A named control, a field and everything outside the picture stay: they are what a planner
        names by id, and the picture only adds a place to act on by point."""
        if self.pictured is None or element.frame is None or element.role in TEXT_ROLES:
            return False
        if has_name_of_its_own(element):
            return False

        return _is_inside(element.frame, self.pictured)

    def left_out_by_picture(self, elements: list[Element]) -> int:
        """How many window elements an attached picture already shows without a name of their own."""
        return sum(1 for element in elements
                   if not self.is_skipped(element) and self.shows_the_picture(element))

    def menu(self, elements: list[Element]) -> list[Element]:
        """The menu-bar items a planner reads, within the menu limit."""
        items = [element for element in elements if self.lists_menu(element)]
        return items if self.max_menu < 0 else items[:self.max_menu]

    def lists_menu(self, element: Element) -> bool:
        """Whether this is a menu-bar item a planner may read: with the content withheld only one with a
        shortcut, and on a page also one the request names and the headers of the menu bar the page draws."""
        if element.kind != "menu":
            return False
        if self.private:
            return bool(element.shortcut)

        is_listed = element.in_web or bool(element.shortcut) or element.id in self.named_menu
        return is_listed or not self.menu_shortcuts_only

    def texts(self, texts: list[str], elements: list[Element]) -> list[str]:
        """The visible texts a planner reads, within the text limit; none when content is withheld.
        elements: the ones it is shown, whose items already say some of the texts."""
        if self.private:
            return []

        left = self.unsaid(texts, elements)
        return left if self.max_texts < 0 else left[:self.max_texts]

    def unsaid(self, texts: list[str], elements: list[Element]) -> list[str]:
        """The texts that the items of these elements do not say, when the items are shown."""
        return not_said(texts, [element.item for element in elements] if self.shows_values else ())


def private_line(element: Element) -> str:
    """One element line with no user content: links, buttons, rows and cells keep the id, kind and
    state flags a brain needs to pick them, but drop their text because that text can be a note
    title, a file name, a mail subject or a project name."""
    line = f"#{element.id} {element.kind}"
    if element.shortcut:
        line += f" {quote_field(element.shortcut)}"
    if element.marked:
        line += " checked"
    if element.focused:
        line += " focused"
    if not element.enabled:
        line += " disabled"
    return line


def projected_line(element: Element, projection: Projection) -> str:
    """One element as a planner reads it under `projection`."""
    if projection.private and (element.kind in _CONTENT_KINDS or element.child_derived):
        return private_line(element)
    return element.line(values=projection.shows_values)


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
    excluded_texts: frozenset[int] = field(default_factory=frozenset, repr=False)
    placed: tuple[Mark, ...] = ()              # the short texts and tiles of a page, each at its place
    whole_texts: tuple[str, ...] = field(default=(), repr=False)      # every text in full, for a wait on this Mac
    texts_out_of_view: tuple[str, ...] = field(default=(), repr=False)     # of a page, where it is scrolled away

    @property
    def is_windowless(self) -> bool:
        """Whether the app answered that it has no window; its menus and its keys still work."""
        return str((self.stats.get("window") or {}).get("error") or "").startswith(NO_WINDOW)

    def document_texts(self) -> list[str]:
        """Exclude captions and navigation from evidence of document content."""
        return [label for index, label in enumerate(self.texts) if index not in self.excluded_texts]

    def get(self, eid: int) -> Element | None:
        """The element with this id, or None."""
        return self._by_id.get(eid)

    def __post_init__(self) -> None:
        self._by_id = {e.id: e for e in self.elements}

    def add(self, elements: list[Element]) -> None:
        """More elements for this snapshot (what was read from the window's pixels)."""
        self.elements.extend(elements)
        self._by_id.update({e.id: e for e in elements})

    def serialize(self, max_elements: int = 220, max_menu: int = 120, max_texts: int = 25,
                  private: bool = False, values: bool = False, menu_shortcuts_only: bool = False) -> str:
        """private=True is the form a planner that sees only controls gets: no visible text of the
        window, no elements read from the pixels, and rows, cells, links and buttons (file names,
        note titles, mail subjects, project names: the user's content) listed without their text.
        Safe control labels (text fields, checkboxes, menu items with a shortcut) are kept. Of
        the menus, only items with a keyboard shortcut: history, bookmarks, recent files and
        window lists have none."""
        projection = Projection(private=private, values=values, max_elements=max_elements,
                                max_menu=max_menu, max_texts=max_texts,
                                menu_shortcuts_only=menu_shortcuts_only)
        return self.render(projection)

    def render(self, projection: Projection) -> str:
        """The element list a planner reads under `projection`."""
        return "\n".join(self.lines(projection))

    def lines(self, projection: Projection) -> Iterator[str]:
        """Yield the projected context in wire order."""
        elements = projection.window(self.elements)
        texts = projection.texts(self.texts, elements)
        menu = projection.menu(self.elements)
        yield from self.lines_for(projection, elements, texts, menu)

    def lines_for(self, projection: Projection, elements: list[Element], texts: list[str],
                  menu: list[Element]) -> Iterator[str]:
        """Yield a selected element, text and menu context in the same wire order."""
        head = f'app "{quote_field(self.app.get("name", ""))}"'
        if self.window and not projection.private:
            head += f' window "{quote_field(self.window)}"'
        yield head
        for element in elements:
            yield projected_line(element, projection)
        if texts:
            yield "text: " + " | ".join(quote_field(text) for text in texts)
        if projection.shows_values:
            yield from mark_lines(self.placed, quote_field)
        for element in menu:
            yield element.line()
