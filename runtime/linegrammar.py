from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from .actionpatterns import DRAW_SHAPES
from .actionwords import COLORS
from .actions import DIRECTIONS, NEW_TAB_WORD, SELECT_WORDS, TAB_WORDS, WINDOW_WORDS
from .host.events import MEDIA, MODS
from .layout import KEYCODES

_LITERAL_ESCAPES = str.maketrans({"\\": "\\\\", '"': '\\"', "\n": "\\n", "\r": "\\r", "\t": "\\t"})
_CLASS_ESCAPES = str.maketrans({"\\": "\\\\", "]": "\\]", "[": "\\[", "^": "\\^", "-": "\\-", "\n": "\\n"})


@dataclass(frozen=True)
class ReplyFrame:
    opens_answer: str = ""        # what the model writes before a plain answer
    opens_thought: str = ""       # and around the thought that may come before it
    closes_thought: str = ""


def literal(text: str) -> str:
    """The text as the grammar writes it: exactly these characters."""
    return f'"{text.translate(_LITERAL_ESCAPES)}"'


def _one_of(words: Iterable[str]) -> str:
    return "(" + " | ".join(literal(word) for word in words) + ")"


# The forms of what follows each verb, "" for the verb alone. A model never asks to `confirm`, so it is left out.
ARGUMENTS: Mapping[str, tuple[str, ...]] = {
    **dict.fromkeys(("open_app", "open_path", "save", "answer"), ("text",)),
    "open_url": (f"text ({literal(f' {NEW_TAB_WORD}')})?",),
    **dict.fromkeys(("press", "open", "menu"), ("target point?", "named")),
    "focus": ("target", "named"),
    "type": ('(target " ")? text', 'named " " text'),
    "key": ('combo (" on " named | times)?',),
    "scroll": (f"{_one_of(DIRECTIONS)} times?", "target"),
    "drag": ('target " " target', 'target " " offset " " offset', "target point point"),
    "tab": (_one_of(TAB_WORDS),),
    "window": (_one_of(WINDOW_WORDS),),
    "select": (_one_of(SELECT_WORDS),),
    **dict.fromkeys(("select_text", "note"), ('(target " ")? text',)),
    "draw": (f'{_one_of(DRAW_SHAPES)} " " target point? (" " text)?',),
    "run": ('text (" " text)*',),
    "again": ('text " " text (" " text " " text)*',),
    "copy": ("", "target", "text"),
    "paste": ("", "target"),
    "remember": ("text",),
    "wait": ("", "text", "seconds", "target point", '("words" | "gone" | "enabled") (" " text)+'),
    **dict.fromkeys(("steer", "place"), ("target point+",)),
    "aim": ("target point point",),
    "hit": (f'target point (point point)? (" " {_one_of(COLORS)})? (" times " [1-9] [0-9]?)?',),
    **dict.fromkeys(("rename", "move_file", "copy_file"), ('text " " text',)),
    **dict.fromkeys(("make_folder", "trash", "list_folder"), ("text",)),
    "look": ("", "target (point point?)?"),
    **dict.fromkeys(("back", "forward", "read", "long", "done", "erase", "copy_page"), ("",)),
}
PARTS = (
    'target ::= "#" number',
    "number ::= [0-9]{1,5}",
    "offset ::= [+-]? number",
    'seconds ::= [0-9]{1,2} ("." [0-9]{1,2})?',
    'point ::= " " number " " number',
    'times ::= " x" [1-9] [0-9]?',
    'named ::= [a-z]+ " " text',
    r'text ::= "\"" ([^"\\\n] | "\\" [^\n])* "\""',
    f'combo ::= ({_one_of(MODS)} "+")* {_one_of((*KEYCODES, *MEDIA))}',
)


def reply_grammar(frame: ReplyFrame, left_out: tuple[str, ...] = ()) -> str:
    """The grammar of a reply that is action lines and nothing else, after a thought when the model writes one.

    Args:
        frame: What this model writes around its thought and its answer.
        left_out: Verbs this reply may not use.

    Returns:
        The rules in the notation of llama.cpp, starting at `root`.
    """
    forms = [literal(f"{verb} ") + f" ({form})" if form else literal(verb)
             for verb, arguments in ARGUMENTS.items() if verb not in left_out for form in arguments]

    return "\n".join((*_opening(frame), r'lines ::= line ("\n" line)* "\n"?', "line ::= " + " | ".join(forms), *PARTS))


def _opening(frame: ReplyFrame) -> tuple[str, ...]:
    answer = literal(frame.opens_answer)
    closing = frame.closes_thought.lstrip()
    if not closing:
        return (f"root ::= {answer} lines",)

    thinking = f"{literal(frame.opens_thought)} thought {literal(closing)}"

    return f"root ::= ({thinking} | {answer}) lines", f"thought ::= {_anything_before(closing)}"


def _anything_before(mark: str) -> str:
    """Any text that does not begin this mark: its first two characters are enough to tell a mark from a text."""
    first, second = (character.translate(_CLASS_ESCAPES) for character in mark.ljust(2)[:2])

    return f"([^{first}] | {literal(mark[0])} [^{second}])*"
