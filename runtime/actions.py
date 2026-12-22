"""Action lines: the contract between any brain and the executor, streamed line by line."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from .actionnumber import ParseError, line_excerpt, parse_number, parse_seconds
from .actionpatterns import DRAG, LINE, MAX_NUMBER_DIGITS as MAX_NUMBER_DIGITS, NAMED, POINT, PROGRAM, QUOTED, SECONDS
from .actiontext import compact_combo, escape, escape_line_breaks, unescape
from .linerepair import LineRepair
from .linestream import MAX_ERROR_LENGTH as MAX_ERROR_LENGTH, MAX_ERRORS as MAX_ERRORS, MAX_LINE_LENGTH, LineBuffer
from .toolmarkup import ToolMarkup, has_tool_markup, record_error

VERBS = ("open_app", "press", "type", "key", "open_url", "open_path", "save", "draw", "note", "erase", "scroll", "drag",
         "copy", "copy_page", "paste", "select", "back", "forward", "tab", "focus", "read", "answer", "open",
         "confirm", "done", "wait", "menu", "select_text", "window", "look", "long", "run", "again")
# Verbs after which the element ids of the snapshot can no longer be trusted.
TREE_CHANGING = ("open_app", "press", "key", "open_url", "open_path", "save", "scroll", "drag",
                 "paste", "back", "forward", "tab", "open", "menu", "window", "run", "again")
# `scroll` takes one of these words, or a #N target (bring that element into view).
DIRECTIONS = ("down", "up", "top", "bottom")
# The verbs that take a bare word instead of a quoted argument, and the words they take.
SELECT_WORDS = ("all",)
TAB_WORDS = ("new", "close", "next", "previous")
# The word after an address in `open_url "https://..." tab`: open it in a new tab.
NEW_TAB_WORD = "tab"
# Where the front window is put: the halves of its screen, all of it, or centred.
WINDOW_WORDS = ("left", "right", "full", "center")
@dataclass(frozen=True)
class Action:
    verb: str
    target: int | None = None      # element id (#N) of the snapshot the brain saw
    text: str | None = None        # quoted argument, the combo of `key`, the direction of `scroll`, the seconds or the event of `wait`
    shape: str | None = None       # draw only
    raw: str = ""
    target2: int | None = None     # drag only: the element to drop onto (#B)
    dx: int | None = None          # drag only: signed horizontal offset, when there is no #B
    dy: int | None = None          # drag only: signed vertical offset, when there is no #B
    start: tuple[int, int] | None = None   # the point inside A a drag begins at, or a click is made on, from A's top-left corner
    end: tuple[int, int] | None = None     # drag only: the point inside A it ends at
    opens_in_new_tab: bool = False         # open_url only: a new tab instead of the tab in front
    kind: str = ""                         # with `label`: a control named by kind and label, found when the line runs
    label: str = ""
    arguments: tuple[str, ...] = ()        # the values of the skill `run` names in `text`, or the old and new ones of `again`
    # Where the line stands in the reply that streamed it; a reply sent again restarts at 0.
    position: int | None = field(default=None, compare=False, repr=False)

    def at(self, position: int) -> Action:
        """This action as the line at `position` of the reply it came in."""
        return replace(self, position=position)

    @property
    def finds_itself(self) -> bool:
        """Whether the line locates and checks its own target when it runs (runtime/world/perform.py)."""
        return self.verb in ("run", "again") or bool(self.kind)

    @property
    def seconds(self) -> float | None:
        """How long a timed wait holds the next line of its reply; None for every other line."""
        is_timed = self.verb == "wait" and bool(self.text) and SECONDS.fullmatch(self.text) is not None
        return float(self.text) if is_timed else None

    @property
    def awaited(self) -> str:
        """What a wait says it stays for ("the download ends"); an empty text for every other line."""
        return self.text or "" if self.verb == "wait" and self.seconds is None else ""

    def _named_line(self) -> str:
        head = f"key {self.text} on" if self.verb == "key" else self.verb
        said = [self.text] if self.verb == "type" else []

        return " ".join([head, self.kind, *(f'"{escape(part or "")}"' for part in (self.label, *said))])

    def line(self) -> str:
        """The action as the line that parses back into it."""
        if self.kind:
            return self._named_line()
        if self.verb in ("run", "again"):
            quoted = self.arguments if self.text is None else (self.text, *self.arguments)
            return " ".join([self.verb, *(f'"{escape(part)}"' for part in quoted)])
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
            if self.verb in ("key", "scroll", "select", "tab", "window") or self.seconds is not None:
                parts.append(escape_line_breaks(self.text))
            else:
                parts.append(f'"{escape(self.text)}"')
        if self.opens_in_new_tab:
            parts.append(NEW_TAB_WORD)
        return " ".join(parts)


def _parse_named(line: str, raw: str, shown: str) -> Action | None:
    """A line that names its control by kind and label, or that stands for several steps; None for any other line."""
    program = PROGRAM.match(line)
    if program is not None:
        quoted = tuple(unescape(part) for part in QUOTED.findall(program[2]))
        if program[1] == "run":
            return Action("run", text=quoted[0], arguments=quoted[1:], raw=raw)
        if len(quoted) % 2 or not all(map(str.strip, quoted)):
            raise ParseError(f"again needs pairs of quoted values, each old one and its new one: {shown}")
        return Action("again", arguments=quoted, raw=raw)

    named = NAMED.match(line)
    if named is None:
        return None
    verb, label = named["verb"] or "key", unescape(named["label"]).strip()
    if not label or (named["text"] is not None) != (verb == "type"):
        raise ParseError(f"a named control needs a label, and a text only for type: {shown}")
    text = unescape(named["text"], verb) if verb == "type" else (named["combo"] or "").lower() or None

    return Action(verb, text=text, kind=named["kind"], label=label, raw=raw)


def parse_line(line: str) -> Action | None:
    """One line -> Action. Blank lines, comments and markdown fences give None."""
    raw = line.rstrip("\n")
    if len(raw) > MAX_LINE_LENGTH:
        raise ParseError(f"action line too long: exceeds {MAX_LINE_LENGTH} characters")
    shown = line_excerpt(raw)
    s = raw.strip()
    if not s or s.startswith(("#", "```", "//")):
        return None
    s = re.sub(r"^(?:[-*]|\d+[.)])\s+", "", s)          # a model that numbers or bullets its lines
    named = _parse_named(s, raw, shown)
    if named is not None:
        return named
    m = DRAG.match(s)
    if m is not None:
        target = parse_number(m["target"], shown)
        if m["target2"] is not None:
            return Action("drag", target=target, target2=parse_number(m["target2"], shown), raw=raw)
        if m["x1"] is not None:
            start = (parse_number(m["x1"], shown), parse_number(m["y1"], shown))
            end = (parse_number(m["x2"], shown), parse_number(m["y2"], shown))
            return Action("drag", target=target, start=start, end=end, raw=raw)
        return Action("drag", target=target, dx=parse_number(m["dx"], shown, True),
                      dy=parse_number(m["dy"], shown, True), raw=raw)
    m = POINT.match(s)
    if m is not None and (m["shape"] or m["label"] is None):
        start = (parse_number(m["x"], shown), parse_number(m["y"], shown))
        return Action(m["verb"] or "draw", target=parse_number(m["target"], shown), start=start, raw=raw,
                      shape=m["shape"], text=unescape(m["label"]) if m["label"] is not None else None)
    m = LINE.match(s)
    if not m or m["verb"] not in VERBS:
        raise ParseError(f"not an action line: {shown}")
    verb = m["verb"]
    target = parse_number(m["target"], shown) if m["target"] is not None else None
    text = unescape(m["text"], verb) if m["text"] is not None else None
    bare = (m["bare"] or "").strip() or None
    shape = m["shape"]
    if verb == "key":
        combo = bare or text
        if not combo or target is not None:
            raise ParseError(f"key needs a combo: {shown}")
        return Action("key", text=compact_combo(combo), raw=raw)
    if verb == "scroll":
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
    if verb == "wait" and bare is not None and (target, text, shape) == (None, None, None):
        return Action("wait", text=parse_seconds(bare, shown), raw=raw)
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
    elif verb in ("run", "again"):
        raise ParseError(f"{verb} needs quoted values and nothing else: {shown}")
    elif verb == "drag":
        raise ParseError(f"drag needs #A #B, #A dx dy or #A x1 y1 x2 y2: {shown}")
    elif verb in ("done", "wait", "back", "forward", "read", "erase", "look", "long"):
        if target is not None or (text is not None and verb != "wait"):      # `wait "what"`: stay until it happens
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
        out += [a] if a is not None else []
    return out


class LineStream:
    """Feed text deltas; get the actions of each line as soon as its newline arrives."""

    def __init__(self) -> None:
        self._markup = ToolMarkup()
        self._line = LineBuffer(self._markup)
        self._repair = LineRepair()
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
        self._read_each(self._repair.left_open(at_end=True), out)
        return out

    def _append(self, delta: str, start: int, end: int) -> None:
        if not self._line.append(delta, start, end):
            record_error(self.errors, f"action line too long: exceeds {MAX_LINE_LENGTH} characters")

    def _end_line(self, out: list[Action]) -> None:
        whole = self._repair.whole(self._line.take_line() or "")
        self._read_each([whole] if whole is not None else self._repair.left_open(), out)

    def _read_each(self, lines: list[str], out: list[Action]) -> None:
        for line in lines if not self._markup.blocks() else []:
            try:
                action = parse_line(line)
            except ParseError as error:
                record_error(self.errors, str(error))
                continue
            if action is not None:
                out.append(action.at(self.emitted))
                self.emitted += 1
