"""The runtime -> overlay wire format, plus the pure geometry and timing the view needs.

Kept out of `app.py` so that the runtime side, and the tests, never import AppKit. Every
message is a frozen dataclass that knows how to serialise itself, and `parse` never raises:
a line the overlay does not understand is dropped, because one bad message must not take
the layer down.

Frames travel as ``[x, y, width, height]`` in global screen points with the origin at the
TOP-left, which is what Accessibility reports. `flip` converts them for AppKit, whose
screens start at the bottom-left; `screen_containing` and `window_frame` place a frame in
the window of the display that holds it. `ViewState` is the per-window visual state itself,
kept here as plain data so the drawing timings are testable without a screen.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import ClassVar

STATES = ("idle", "listening", "thinking", "acting")


def _is_number(value) -> bool:
    """True for a real number: JSON booleans are `int` in Python and must not pass."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class Message:
    """What all messages share: the `type` discriminator and the one-line JSON shape."""

    kind: ClassVar[str]

    def to_json(self) -> str:
        return json.dumps({"type": self.kind, **asdict(self)}, ensure_ascii=False, separators=(",", ":"))


@dataclass(frozen=True)
class State(Message):
    """What the agent is doing; drives the colour of the dot in the pill."""

    value: str
    kind: ClassVar[str] = "state"

    def __post_init__(self) -> None:
        if self.value not in STATES:
            raise ValueError(f"unknown state {self.value!r}")


@dataclass(frozen=True)
class Transcript(Message):
    """The live transcript. `lang` is the language code the speech model is listening for."""

    text: str
    lang: str = ""
    kind: ClassVar[str] = "transcript"

    def __post_init__(self) -> None:
        if not isinstance(self.text, str) or not isinstance(self.lang, str):
            raise ValueError("text and lang must be strings")


@dataclass(frozen=True)
class Ring(Message):
    """A ring around an element the agent is about to touch, gone after `ms` milliseconds."""

    frame: Sequence[float]
    label: str = ""
    ms: float = 1200
    kind: ClassVar[str] = "ring"

    def __post_init__(self) -> None:
        try:
            frame = list(self.frame)
        except TypeError as e:
            raise ValueError("frame must be [x, y, width, height]") from e
        if len(frame) != 4 or not all(_is_number(v) for v in frame):
            raise ValueError("frame must be [x, y, width, height]")
        if not _is_number(self.ms) or self.ms < 0:
            raise ValueError("ms must be a non-negative number")
        if not isinstance(self.label, str):
            raise ValueError("label must be a string")
        object.__setattr__(self, "frame", frame)


@dataclass(frozen=True)
class Confirm(Message):
    """A question shown with a countdown while `runtime/safety.py` waits for an answer."""

    question: str
    seconds: float
    kind: ClassVar[str] = "confirm"

    def __post_init__(self) -> None:
        if not isinstance(self.question, str):
            raise ValueError("question must be a string")
        if not _is_number(self.seconds) or self.seconds < 0:
            raise ValueError("seconds must be a non-negative number")


@dataclass(frozen=True)
class Answer(Message):
    """What the agent says back, spoken and shown above the pill for `seconds`."""

    text: str
    seconds: float = 8.0
    kind: ClassVar[str] = "answer"

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise ValueError("text must be a string")
        if not _is_number(self.seconds) or self.seconds < 0:
            raise ValueError("seconds must be a non-negative number")


@dataclass(frozen=True)
class Clear(Message):
    """Back to a quiet, idle layer."""

    kind: ClassVar[str] = "clear"


@dataclass(frozen=True)
class Quit(Message):
    """End of input's explicit twin: the helper should exit."""

    kind: ClassVar[str] = "quit"


AnyMessage = State | Transcript | Ring | Confirm | Answer | Clear | Quit


def parse(line: str) -> AnyMessage | None:
    """One stdin line -> message; None for anything unknown or malformed, never an exception."""
    try:
        raw = json.loads(line)
    except (TypeError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    try:
        kind = raw.get("type")
        if kind == "state":
            return State(raw["value"])
        if kind == "transcript":
            return Transcript(raw["text"], raw.get("lang") or "")
        if kind == "ring":
            return Ring(raw["frame"], raw.get("label") or "", raw.get("ms", 1200))
        if kind == "confirm":
            return Confirm(raw["question"], raw["seconds"])
        if kind == "answer":
            return Answer(raw["text"], raw.get("seconds", 8.0))
        if kind == "clear":
            return Clear()
        if kind == "quit":
            return Quit()
    except (KeyError, TypeError, ValueError):
        return None
    return None


def flip(frame: Sequence[float], screen_height: float) -> list[float]:
    """Accessibility coordinates (origin top-left) -> AppKit's (origin bottom-left)."""
    x, y, width, height = frame
    return [x, screen_height - y - height, width, height]


def screen_containing(
    frame: Sequence[float],
    screens: Sequence[Sequence[float]],
    main_height: float,
    fallback: int = 0,
) -> int:
    """Index of the display whose AppKit rectangle holds an element frame's centre.

    Rings belong to the display the element sits on, so this decides which window draws
    them. `fallback` is the main display's index: an element off every screen (or on a
    display that just went away) still has to land somewhere.
    """
    x, y, width, height = flip(frame, main_height)
    centre_x, centre_y = x + width / 2.0, y + height / 2.0
    for index, screen in enumerate(screens):
        sx, sy, sw, sh = screen
        if sx <= centre_x <= sx + sw and sy <= centre_y <= sy + sh:
            return index
    return fallback


def window_frame(
    frame: Sequence[float], screen: Sequence[float], main_height: float
) -> list[float]:
    """An element frame -> the same rectangle inside the window that covers `screen`.

    A window's view draws in its own coordinates, with the window's bottom-left as the
    origin, so a global AppKit frame shifts by the screen's origin.
    """
    x, y, width, height = flip(frame, main_height)
    sx, sy = screen[0], screen[1]
    return [x - sx, y - sy, width, height]


CLEAR_DELAY_S = 1.5         # the idle transcript stays readable this long before it clears
ANSWER_LINES = 4            # the answer panel shows at most this many lines
ELLIPSIS = "…"


def wrap_lines(text: str, max_chars: int, max_lines: int = ANSWER_LINES) -> list[str]:
    """Greedily wrap `text` into at most `max_lines` lines of at most `max_chars` characters.

    The layout is pure so it can be tested without a screen: `max_chars` comes from the
    caller's font measurement. When words do not fit, the last line ends in an ellipsis.
    """
    if max_chars < 1 or max_lines < 1:
        return []
    words = str(text).split()
    if not words:
        return []
    lines: list[str] = []
    current = ""
    index = 0
    while index < len(words):
        word = words[index]
        if current and len(current) + 1 + len(word) > max_chars:
            lines.append(current)
            current = ""
            if len(lines) == max_lines:
                break
            continue
        current = word if not current else f"{current} {word}"
        index += 1
    if index >= len(words):
        if current:
            lines.append(current)
        return lines[:max_lines]
    # The line budget ran out with words left: mark the cut on the line it happened.
    lines = lines[:max_lines]
    last = lines[-1]
    if len(last) >= max_chars:
        last = last[: max_chars - 1].rstrip()
    lines[-1] = last + ELLIPSIS
    return lines


class ViewState:
    """What one overlay window shows, as plain data, so its timing is testable.

    `app.py` owns one per display and only paints it. The state is deliberately dumb: it
    takes a message and a monotonic timestamp and reports whether the window must redraw,
    which keeps every timing rule (the idle text clearing, an expiring ring forcing a final
    paint) out of the AppKit code.
    """

    def __init__(
        self,
        screens: Sequence[Sequence[float]],
        main_height: float,
        index: int,
        main_index: int = 0,
    ) -> None:
        self.screens = list(screens)
        self.main_height = main_height
        self.index = index
        self.main_index = main_index
        self.value = "idle"
        self.text = ""
        self.ring: tuple[list[float], str, float] | None = None
        self.confirm: tuple[str, float] | None = None
        self.answer: tuple[str, float] | None = None
        self.text_until: float | None = None

    @property
    def is_main(self) -> bool:
        """The status pill and the confirmation live on the main display only."""
        return self.index == self.main_index

    def apply(self, msg: AnyMessage, now: float) -> bool:
        """Take one message; True when this window must redraw."""
        if isinstance(msg, State):
            if not self.is_main:
                return False
            self.value = msg.value
            self.text_until = None
            if msg.value == "listening":
                self.answer = None
            if msg.value == "idle":
                self.text_until = now + CLEAR_DELAY_S
            return True
        if isinstance(msg, Transcript):
            if not self.is_main:
                return False
            self.text = msg.text
            self.answer = None
            self.text_until = None
            return True
        if isinstance(msg, Ring):
            owner = screen_containing(msg.frame, self.screens, self.main_height, self.main_index)
            if owner != self.index:
                return False
            self.ring = (
                window_frame(msg.frame, self.screens[self.index], self.main_height),
                msg.label,
                now + msg.ms / 1000.0,
            )
            return True
        if isinstance(msg, Confirm):
            if not self.is_main:
                return False
            self.confirm = (msg.question, now + msg.seconds)
            return True
        if isinstance(msg, Answer):
            if not self.is_main:
                return False
            self.answer = (msg.text, now + msg.seconds)
            return True
        if isinstance(msg, Clear):
            self.value, self.text, self.ring, self.confirm = "idle", "", None, None
            self.answer = None
            self.text_until = None
            return True
        return False

    def tick(self, now: float) -> bool:
        """Retire what expired; True while the window still needs a redraw.

        A redraw is asked for when anything was retired, the last ring has to be painted
        once more to erase it, and kept up while a ring or a countdown is fading.
        """
        changed = False
        if self.ring is not None and now >= self.ring[2]:
            self.ring = None
            changed = True
        if self.confirm is not None and now >= self.confirm[1]:
            self.confirm = None
            changed = True
        if self.answer is not None and now >= self.answer[1]:
            self.answer = None
            changed = True
        if self.text_until is not None and now >= self.text_until:
            self.text = ""
            self.text_until = None
            changed = True
        return changed or self.ring is not None or self.confirm is not None
