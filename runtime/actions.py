"""Action lines: the contract between any brain and the executor, streamed line by line."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from .actiontext import escape, escape_line_breaks, unescape
from .linestream import MAX_ERROR_LENGTH, MAX_ERRORS, MAX_LINE_LENGTH, LineBuffer
from .toolmarkup import ToolMarkup, has_tool_markup, record_error

VERBS = ("open_app", "press", "type", "key", "open_url", "open_path", "save", "draw", "note", "erase", "scroll", "drag",
         "copy", "copy_page", "paste", "select", "back", "forward", "tab", "focus", "read", "answer", "open",
         "confirm", "done", "wait", "menu", "select_text", "window", "look", "long")
# Verbs after which the element ids of the snapshot can no longer be trusted.
TREE_CHANGING = ("open_app", "press", "key", "open_url", "open_path", "save", "scroll", "drag",
                 "paste", "back", "forward", "tab", "open", "menu", "window")
# `scroll` takes one of these words, or a #N target (bring that element into view).
DIRECTIONS = ("down", "up", "top", "bottom")
# The shapes a mark is drawn with; a client draws one it does not know as a box.
DRAW_SHAPES = ("circle", "box", "underline", "highlight", "arrow", "text")
# The verbs that take a bare word instead of a quoted argument, and the words they take.
SELECT_WORDS = ("all",)
TAB_WORDS = ("new", "close", "next", "previous")
# The word after an address in `open_url "https://..." tab`: open it in a new tab.
NEW_TAB_WORD = "tab"
# Where the front window is put: the halves of its screen, all of it, or centred.
WINDOW_WORDS = ("left", "right", "full", "center")
MAX_NUMBER_DIGITS = 12

_NUMBER = re.compile(r"(?P<sign>[+-]?)(?P<digits>[0-9]+)")
_LINE = re.compile(
    rf"""^\s*(?P<verb>[a-z_]+)
        (?:\s+(?P<shape>{"|".join(DRAW_SHAPES)}))?
        (?:\s+\#(?P<target>\d+))?
        (?:\s+"(?P<text>(?:[^"\\]|\\.)*)")?
        (?:\s+(?P<bare>[^\s"#][^"#]*?))?
        \s*$""",
    re.X,
)

# `drag` has its own shape because every form is exact and a malformed drag must be rejected,
# never half-read: `drag #A #B`, `drag #A dx dy` or `drag #A x1 y1 x2 y2`.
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


_POINT = re.compile(rf'^(?:(?P<verb>press|open|menu)|draw\s+(?P<shape>{"|".join(DRAW_SHAPES)}))'
                    r'\s+\#(?P<target>\d+)\s+(?P<x>\d+)\s+(?P<y>\d+)(?:\s+"(?P<label>(?:[^"\\]|\\.)*)")?$')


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
    opens_in_new_tab: bool = False         # open_url only: a new tab instead of the tab in front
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
            if self.verb in ("key", "scroll", "select", "tab", "window"):
                parts.append(escape_line_breaks(self.text))
            else:
                parts.append(f'"{escape(self.text)}"')
        if self.opens_in_new_tab:
            parts.append(NEW_TAB_WORD)
        return " ".join(parts)


def _line_excerpt(raw: str) -> str:
    limit = MAX_ERROR_LENGTH // 10
    return repr(raw) if len(raw) <= limit else repr(raw[:limit]) + "..."


def _parse_number(text: str, shown: str, allow_sign: bool = False) -> int:
    match = _NUMBER.fullmatch(text)
    if match is None or (match["sign"] and not allow_sign) or len(match["digits"]) > MAX_NUMBER_DIGITS:
        raise ParseError(f"number exceeds {MAX_NUMBER_DIGITS} digits or is malformed: {shown}")
    return int(text)


def parse_line(line: str) -> Action | None:
    """One line -> Action. Blank lines, comments and markdown fences give None."""
    raw = line.rstrip("\n")
    if len(raw) > MAX_LINE_LENGTH:
        raise ParseError(f"action line too long: exceeds {MAX_LINE_LENGTH} characters")
    shown = _line_excerpt(raw)
    s = raw.strip()
    if not s or s.startswith(("#", "```", "//")):
        return None
    s = re.sub(r"^(?:[-*]|\d+[.)])\s+", "", s)          # a model that numbers or bullets its lines
    m = _DRAG.match(s)
    if m is not None:
        target = _parse_number(m["target"], shown)
        if m["target2"] is not None:
            return Action("drag", target=target, target2=_parse_number(m["target2"], shown), raw=raw)
        if m["x1"] is not None:
            start = (_parse_number(m["x1"], shown), _parse_number(m["y1"], shown))
            end = (_parse_number(m["x2"], shown), _parse_number(m["y2"], shown))
            return Action("drag", target=target, start=start, end=end, raw=raw)
        return Action("drag", target=target, dx=_parse_number(m["dx"], shown, True),
                      dy=_parse_number(m["dy"], shown, True), raw=raw)
    m = _POINT.match(s)
    if m is not None and (m["shape"] or m["label"] is None):
        start = (_parse_number(m["x"], shown), _parse_number(m["y"], shown))
        return Action(m["verb"] or "draw", target=_parse_number(m["target"], shown), start=start, raw=raw,
                      shape=m["shape"], text=unescape(m["label"]) if m["label"] is not None else None)
    m = _LINE.match(s)
    if not m or m["verb"] not in VERBS:
        raise ParseError(f"not an action line: {shown}")
    verb = m["verb"]
    target = _parse_number(m["target"], shown) if m["target"] is not None else None
    text = unescape(m["text"]) if m["text"] is not None else None
    bare = (m["bare"] or "").strip() or None
    shape = m["shape"]
    if verb == "key":
        combo = bare or text
        if not combo or target is not None:
            raise ParseError(f"key needs a combo: {shown}")
        return Action("key", text=combo.lower().replace(" ", ""), raw=raw)
    if verb == "scroll":
        # Exactly one of a direction word or a #N target: "scroll down" or "scroll #12".
        if text is not None and bare is not None:
            raise ParseError(f"scroll takes one direction, not two: {shown}")
        direction = (bare or text or "").strip().lower()
        if target is not None:
            if direction or shape is not None:
                raise ParseError(f"scroll takes a direction or #N, not both: {shown}")
            return Action("scroll", target=target, raw=raw)
        if not direction or shape is not None or direction not in DIRECTIONS:
            raise ParseError(f"scroll needs one of {', '.join(DIRECTIONS)} or #N: {shown}")
        return Action("scroll", text=direction, raw=raw)
    if verb in ("select", "tab", "window"):
        # A bare word, never a quoted one: the syntax is exactly `select all` / `tab next` /
        # `window left`.
        word = (bare or "").strip().lower()
        words = {"select": SELECT_WORDS, "tab": TAB_WORDS, "window": WINDOW_WORDS}[verb]
        if target is not None or text is not None or shape is not None or word not in words:
            raise ParseError(f"{verb} takes one of {', '.join(words)}: {shown}")
        return Action(verb, text=word, raw=raw)
    if verb == "open_url":
        word = (bare or "").strip().lower()
        if not text or target is not None or shape is not None or word not in ("", NEW_TAB_WORD):
            raise ParseError(f'open_url needs one quoted address, then optionally "{NEW_TAB_WORD}": {shown}')
        return Action("open_url", text=text, opens_in_new_tab=word == NEW_TAB_WORD, raw=raw)
    if bare is not None:
        raise ParseError(f"unexpected text in {shown}")
    if verb in ("open_app", "open_path", "save", "confirm", "answer"):
        if not text or target is not None:
            raise ParseError(f"{verb} needs one quoted argument: {shown}")
    elif verb == "copy":
        # Plain `copy` copies the selection; otherwise exactly one of a #N or a text.
        if target is not None and text is not None:
            raise ParseError(f"copy takes #N or one quoted text, not both: {shown}")
        if text is not None and not text:
            raise ParseError(f"copy needs a text or #N: {shown}")
    elif verb == "paste":
        if text is not None:
            raise ParseError(f"paste takes no text: {shown}")
    elif verb == "copy_page":
        if target is not None or text is not None:
            raise ParseError(f"copy_page takes nothing: {shown}")
    elif verb in ("open", "focus", "menu", "press"):
        # `open #N` is what a double click does to an item of a list; `menu #N` shows its own menu,
        # whose items are the menuitem lines of the next screen.
        if target is None or text is not None:
            raise ParseError(f"{verb} needs #N: {shown}")
    elif verb == "select_text":
        # `select_text "words"`: select exactly those words in the text that has the keyboard,
        # or in #N. What comes next (a key, a type, a copy) acts on them.
        if not text:
            raise ParseError(f"select_text needs a quoted text: {shown}")
    elif verb == "type":
        if text is None:
            raise ParseError(f"type needs a quoted text: {shown}")
    elif verb == "draw":
        if shape is None or target is None:
            raise ParseError(f"draw needs a shape and #N: {shown}")
    elif verb == "note":
        # A bubble on its own, or beside an element: `note "text"` / `note #N "text"`.
        if not text:
            raise ParseError(f"note needs a quoted text: {shown}")
    elif verb == "drag":
        # The two valid shapes are read above; anything reaching here is malformed.
        raise ParseError(f"drag needs #A #B, #A dx dy or #A x1 y1 x2 y2: {shown}")
    elif verb in ("done", "wait", "back", "forward", "read", "erase", "look", "long"):
        if target is not None or text is not None:
            raise ParseError(f"{verb} takes no arguments: {shown}")
    if shape and verb != "draw":
        raise ParseError(f"unexpected shape in {shown}")
    return Action(verb, target=target, text=text, shape=shape, raw=raw)


def parse(text: str) -> list[Action]:
    """Every valid action of a block of text; invalid lines and markup replies are skipped."""
    if any(has_tool_markup(line) for line in text.splitlines()):
        return []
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
    """Feed text deltas; get the actions of each line as soon as its newline arrives."""

    def __init__(self) -> None:
        self._markup = ToolMarkup()
        self._line = LineBuffer(self._markup)
        self.errors: list[str] = self._markup.errors
        self.emitted = 0

    @property
    def buf(self) -> str:
        """The text of the unfinished line."""
        return self._line.text

    def feed(self, delta: str) -> list[Action]:
        """Consume one text delta and return the actions of the lines it completes."""
        out: list[Action] = []
        start = 0
        while (newline := delta.find("\n", start)) >= 0:
            self._append(delta, start, newline)
            self._end_line(out)
            start = newline + 1
        self._append(delta, start, len(delta))
        return out

    def finish(self) -> list[Action]:
        """End the stream, returning the action of its last line if it is complete."""
        out: list[Action] = []
        self._end_line(out)
        return out

    def _append(self, delta: str, start: int, end: int) -> None:
        if not self._line.append(delta, start, end):
            record_error(self.errors, f"action line too long: exceeds {MAX_LINE_LENGTH} characters")

    def _end_line(self, out: list[Action]) -> None:
        line = self._line.take_line()
        if line is not None:
            self._take(line, out)

    def _take(self, line: str, out: list[Action]) -> None:
        if self._markup.blocks():
            return
        try:
            action = parse_line(line)
        except ParseError as error:
            record_error(self.errors, str(error))
            return
        if action is not None:
            out.append(action.at(self.emitted))
            self.emitted += 1
