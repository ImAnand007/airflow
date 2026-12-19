"""Action lines: the contract between any brain (planner, selector) and the executor.

    open_app "Spotify"
    press #12
    type #7 "Spinetta"
    type "Spinetta"
    key cmd+l
    open_url "https://..."
    open_path "~/Downloads"
    draw circle #12 "acá"
    note "Te escucho."
    note #12 "Este botón exporta"
    erase
    scroll down
    scroll #12
    drag #12 #30
    drag #12 0 120
    copy
    copy #12
    copy "text"
    copy_page
    open #12
    paste
    paste #12
    select all
    select_text "palabra"
    select_text #12 "palabra"
    menu #12
    back
    forward
    tab new
    tab close
    tab next
    tab previous
    focus #12
    read
    answer "text"
    window left
    window right
    window full
    window center
    confirm "¿Mando el mail a Franco?"
    done

One action per line, so a streaming brain can be executed line by line: `LineStream.feed`
takes text deltas and returns the actions of every line that is now complete.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

VERBS = ("open_app", "press", "type", "key", "open_url", "open_path", "draw", "note", "erase", "scroll", "drag",
         "copy", "copy_page", "paste", "select", "back", "forward", "tab", "focus", "read", "answer", "open",
         "confirm", "done", "wait", "menu", "select_text", "window", "look", "long")
# Verbs after which the element ids of the snapshot can no longer be trusted.
TREE_CHANGING = ("open_app", "press", "key", "open_url", "open_path", "scroll", "drag",
                 "paste", "back", "forward", "tab", "open", "menu", "window")
# `scroll` takes one of these words, or a #N target (bring that element into view).
DIRECTIONS = ("down", "up", "top", "bottom")
# The shapes a mark is drawn with; a client draws one it does not know as a box.
DRAW_SHAPES = ("circle", "box", "underline", "highlight", "arrow", "text")
# The verbs that take a bare word instead of a quoted argument, and the words they take.
SELECT_WORDS = ("all",)
TAB_WORDS = ("new", "close", "next", "previous")
# Where the front window is put: the halves of its screen, all of it, or centred.
WINDOW_WORDS = ("left", "right", "full", "center")

_LINE = re.compile(
    rf"""^\s*(?P<verb>[a-z_]+)
        (?:\s+(?P<shape>{"|".join(DRAW_SHAPES)}))?
        (?:\s+\#(?P<target>\d+))?
        (?:\s+"(?P<text>(?:[^"\\]|\\.)*)")?
        (?:\s+(?P<bare>[^\s"#][^"#]*?))?
        \s*$""",
    re.X,
)

# `drag` is the one verb with two targets, so it needs its own shape: `drag #A #B` (onto an
# element), `drag #A dx dy` (by an offset) or `drag #A x1 y1 x2 y2` (between two points inside A,
# each from its top-left corner: how a shape is drawn on a surface). Every form is exact: the general line below
# cannot carry a second `#N`, so a malformed drag must be rejected, never half-read.
_DRAG = re.compile(
    r"""^\s*(?P<verb>drag)
        \s+\#(?P<target>\d+)
        (?:
            \s+\#(?P<target2>\d+)
          | \s+(?P<x1>\d+)\s+(?P<y1>\d+)\s+(?P<x2>\d+)\s+(?P<y2>\d+)
          | \s+(?P<dx>[+-]?\d+)\s+(?P<dy>[+-]?\d+)
        )
        \s*$""",
    re.X,
)


# A click on a point inside an element, counted from its top-left corner: how something that has
# no name is pressed, once a picture has shown where it is (runtime/look.py).
_POINT = re.compile(r"^\s*(?P<verb>press|open|menu)\s+\#(?P<target>\d+)\s+(?P<x>\d+)\s+(?P<y>\d+)\s*$")


class ParseError(ValueError):
    pass


@dataclass(frozen=True)
class Action:
    verb: str
    target: int | None = None      # element id (#N) of the snapshot the brain saw
    text: str | None = None        # quoted argument, or the key combo for `key`, or the direction for `scroll`
    shape: str | None = None       # draw only
    raw: str = ""
    target2: int | None = None     # drag only: the element to drop onto (#B)
    dx: int | None = None          # drag only: signed horizontal offset, when there is no #B
    dy: int | None = None          # drag only: signed vertical offset, when there is no #B
    start: tuple[int, int] | None = None   # the point inside A a drag begins at, or a click is made on, from A's top-left corner
    end: tuple[int, int] | None = None     # drag only: the point inside A it ends at
    # Where the line stands in the reply that streamed it; a reply sent again restarts at 0.
    position: int | None = field(default=None, compare=False, repr=False)

    def at(self, position: int) -> Action:
        """This action as the line at `position` of the reply it came in."""
        return replace(self, position=position)

    def line(self) -> str:
        parts = [self.verb]
        if self.shape:
            parts.append(self.shape)
        if self.target is not None:
            parts.append(f"#{self.target}")
        if self.verb == "drag":
            # The offset form carries both numbers; the element form the second target.
            if self.target2 is not None:
                parts.append(f"#{self.target2}")
            elif self.start is not None and self.end is not None:
                parts.append(f"{self.start[0]} {self.start[1]} {self.end[0]} {self.end[1]}")
            elif self.dx is not None and self.dy is not None:
                parts.append(f"{self.dx} {self.dy}")
            return " ".join(parts)
        if self.start is not None:
            parts.append(f"{self.start[0]} {self.start[1]}")
        if self.text is not None:
            parts.append(self.text if self.verb in ("key", "scroll", "select", "tab", "window")
                         else '"' + self.text.replace('\\', '\\\\').replace('"', '\\"') + '"')
        return " ".join(parts)


def _unescape(s: str) -> str:
    return re.sub(r"\\(.)", r"\1", s)


def parse_line(line: str) -> Action | None:
    """One line -> Action. Blank lines, comments and markdown fences give None."""
    raw = line.rstrip("\n")
    s = raw.strip()
    if not s or s.startswith(("#", "```", "//")):
        return None
    s = re.sub(r"^(?:[-*]|\d+[.)])\s+", "", s)          # a model that numbers or bullets its lines
    m = _DRAG.match(s)
    if m is not None:
        if m["target2"] is not None:
            return Action("drag", target=int(m["target"]), target2=int(m["target2"]), raw=raw)
        if m["x1"] is not None:
            return Action("drag", target=int(m["target"]), start=(int(m["x1"]), int(m["y1"])), end=(int(m["x2"]), int(m["y2"])), raw=raw)
        return Action("drag", target=int(m["target"]), dx=int(m["dx"]), dy=int(m["dy"]), raw=raw)
    m = _POINT.match(s)
    if m is not None:
        return Action(m["verb"], target=int(m["target"]), start=(int(m["x"]), int(m["y"])), raw=raw)
    m = _LINE.match(s)
    if not m or m["verb"] not in VERBS:
        raise ParseError(f"not an action line: {raw!r}")
    verb = m["verb"]
    target = int(m["target"]) if m["target"] is not None else None
    text = _unescape(m["text"]) if m["text"] is not None else None
    bare = (m["bare"] or "").strip() or None
    shape = m["shape"]
    if verb == "key":
        combo = bare or text
        if not combo or target is not None:
            raise ParseError(f"key needs a combo: {raw!r}")
        return Action("key", text=combo.lower().replace(" ", ""), raw=raw)
    if verb == "scroll":
        # Exactly one of a direction word or a #N target: "scroll down" or "scroll #12".
        if text is not None and bare is not None:
            raise ParseError(f"scroll takes one direction, not two: {raw!r}")
        direction = (bare or text or "").strip().lower()
        if target is not None:
            if direction or shape is not None:
                raise ParseError(f"scroll takes a direction or #N, not both: {raw!r}")
            return Action("scroll", target=target, raw=raw)
        if not direction or shape is not None or direction not in DIRECTIONS:
            raise ParseError(f"scroll needs one of {', '.join(DIRECTIONS)} or #N: {raw!r}")
        return Action("scroll", text=direction, raw=raw)
    if verb in ("select", "tab", "window"):
        # A bare word, never a quoted one: the syntax is exactly `select all` / `tab next` /
        # `window left`.
        word = (bare or "").strip().lower()
        words = {"select": SELECT_WORDS, "tab": TAB_WORDS, "window": WINDOW_WORDS}[verb]
        if target is not None or text is not None or shape is not None or word not in words:
            raise ParseError(f"{verb} takes one of {', '.join(words)}: {raw!r}")
        return Action(verb, text=word, raw=raw)
    if bare is not None:
        raise ParseError(f"unexpected text in {raw!r}")
    if verb in ("open_app", "open_url", "open_path", "confirm", "answer"):
        if not text or target is not None:
            raise ParseError(f"{verb} needs one quoted argument: {raw!r}")
    elif verb == "copy":
        # Plain `copy` copies the selection; otherwise exactly one of a #N or a text.
        if target is not None and text is not None:
            raise ParseError(f"copy takes #N or one quoted text, not both: {raw!r}")
        if text is not None and not text:
            raise ParseError(f"copy needs a text or #N: {raw!r}")
    elif verb == "paste":
        if text is not None:
            raise ParseError(f"paste takes no text: {raw!r}")
    elif verb == "open":
        # `open #N`: what a double click does to an item of a list (a file, a folder, a song).
        if target is None or text is not None:
            raise ParseError(f"open needs #N: {raw!r}")
    elif verb == "copy_page":
        if target is not None or text is not None:
            raise ParseError(f"copy_page takes nothing: {raw!r}")
    elif verb == "focus":
        if target is None or text is not None:
            raise ParseError(f"focus needs #N: {raw!r}")
    elif verb == "menu":
        # `menu #N`: what a secondary click does, the element's own menu. Its items are in the
        # next screen.
        if target is None or text is not None:
            raise ParseError(f"menu needs #N: {raw!r}")
    elif verb == "select_text":
        # `select_text "words"`: select exactly those words in the text that has the keyboard,
        # or in #N. What comes next (a key, a type, a copy) acts on them.
        if not text:
            raise ParseError(f"select_text needs a quoted text: {raw!r}")
    elif verb == "press":
        if target is None or text is not None:
            raise ParseError(f"press needs #N: {raw!r}")
    elif verb == "type":
        if text is None:
            raise ParseError(f"type needs a quoted text: {raw!r}")
    elif verb == "draw":
        if shape is None or target is None:
            raise ParseError(f"draw needs a shape and #N: {raw!r}")
    elif verb == "note":
        # A bubble on its own, or beside an element: `note "text"` / `note #N "text"`.
        if not text:
            raise ParseError(f"note needs a quoted text: {raw!r}")
    elif verb == "drag":
        # The two valid shapes are read above; anything reaching here is malformed.
        raise ParseError(f"drag needs #A #B, #A dx dy or #A x1 y1 x2 y2: {raw!r}")
    elif verb in ("done", "wait", "back", "forward", "read", "erase", "look", "long"):
        if target is not None or text is not None:
            raise ParseError(f"{verb} takes no arguments: {raw!r}")
    if shape and verb != "draw":
        raise ParseError(f"unexpected shape in {raw!r}")
    return Action(verb, target=target, text=text, shape=shape, raw=raw)


def parse(text: str) -> list[Action]:
    """Every valid action of a block of text; invalid lines are skipped."""
    out = []
    for line in text.splitlines():
        try:
            a = parse_line(line)
        except ParseError:
            continue
        if a is not None:
            out.append(a)
    return out


class LineStream:
    """Feed text deltas; get the actions of each line as soon as its newline arrives.

    Each action carries its position among the lines of this stream, so a reply that a provider
    sends again from its start (after a retry) repeats positions and runs once (runtime/revision.py).
    """

    def __init__(self):
        self.buf = ""
        self.errors: list[str] = []
        self.emitted = 0

    def feed(self, delta: str) -> list[Action]:
        self.buf += delta
        out = []
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            self._take(line, out)
        return out

    def finish(self) -> list[Action]:
        out: list[Action] = []
        line, self.buf = self.buf, ""
        self._take(line, out)
        return out

    def _take(self, line: str, out: list) -> None:
        try:
            a = parse_line(line)
        except ParseError as e:
            self.errors.append(str(e))
            return
        if a is not None:
            out.append(a.at(self.emitted))
            self.emitted += 1
