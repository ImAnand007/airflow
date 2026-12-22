from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from functools import lru_cache
from itertools import dropwhile, islice
from typing import TYPE_CHECKING

from .actions import Action, parse_line
from .clipboard_shortcuts import normalized_keys
from .lang import available, document, fold
from .relevance.tokens import words
from .result import DONE
from .snapshot import Element
from .world.phrasing import listed_in, naming_words, spoken

if TYPE_CHECKING:
    from .session_types import Report

FORMAT_KEYS = frozenset(("cmd+b", "cmd+i", "cmd+u"))
# With a point of a picture, or on something that is content, a press may select what it lands on.
VERBS_THAT_SELECT_NOTHING = frozenset(("press", "focus", "menu", "scroll", "open_app", "open_path", "open_url", "wait",
                                       "look", "read", "done"))
CONTENT_KINDS = frozenset(("row", "cell", "link", "icon", "column", "canvas"))


def names_its_text(request: str, code: str) -> bool:
    """Whether a request says which text a format is for: "make the title bold", and not "turn on bold"."""
    named = naming_words(tuple(word.folded for word in spoken(request)), code)
    formats = _listed(code, "names")
    if formats.isdisjoint(named):
        return False

    first, *others = named
    return any(word not in formats and word not in _listed(code, "beside") for word in others)


def names_one_word(request: str, code: str) -> bool:
    """Whether the text a format is for is one word of a longer one: "make the word Friday bold"."""
    said = {word.folded for word in spoken(request)}

    return names_its_text(request, code) and not said.isdisjoint(_listed(code, "one_word"))


def changes_words(request: str, code: str) -> bool:
    """Whether a request erases, replaces or formats some words already written: "delete the phrase See you"."""
    said, verbs = [word.folded for word in spoken(request)], _listed(code, "changes")
    if not _listed(code, "whole").isdisjoint(said):
        return False
    if names_its_text(request, code):
        return True

    after = dropwhile(lambda word: word not in verbs, said)
    opening = frozenset(fold(str(word)) for name in ("articles", "determiners") for word in listed_in(code, "fast", name))
    changed = next((word for word in islice(after, 1, None) if word not in opening), None)

    return changed is not None and changed not in _listed(code, "objects")


def formats_nothing(steps: Iterable[Action]) -> bool:
    """Whether these steps turn a format on or off and none of them can have selected or written the text for it."""
    taken = tuple(steps)

    return any(map(_is_a_format, taken)) and all(_is_a_format(step) or _selects_nothing(step) for step in taken)


def missed_its_text(report: Report) -> bool:
    """Whether a task that names a text to format only pressed the format, which then acts on nothing it named."""
    if not names_its_text(report.transcript, report.lang):
        return False

    done = (entry for entry in report.actions if entry["status"] == DONE)
    lines = ((entry, parse_line(entry["line"])) for entry in done)

    return formats_nothing(replace(line, kind=entry.get("kind") or line.kind, label=entry.get("label") or line.label)
                           for entry, line in lines if line is not None)


def is_format_control(element: Element) -> bool:
    """Whether a control of the window, and not an item of the menu bar, turns a format of the text on or off."""
    return element.enabled and element.kind != "menu" and not _names().isdisjoint(words(element.label))


def sets_a_format(line: str) -> bool:
    """Whether a line of what was executed turned a format on or off, with its key or by the name of its control."""
    verb, _, rest = line.partition(" ")
    if verb == "key":
        return normalized_keys(rest) in FORMAT_KEYS

    return verb == "press" and not _names().isdisjoint(words(rest))


def _is_a_format(step: Action) -> bool:
    if step.verb == "key":
        return normalized_keys(step.text or "") in FORMAT_KEYS

    return step.verb == "press" and _selects_nothing(step) and not _names().isdisjoint(words(step.label))


def _selects_nothing(step: Action) -> bool:
    return step.verb in VERBS_THAT_SELECT_NOTHING and step.start is None and step.kind not in CONTENT_KINDS


@lru_cache(maxsize=1)
def _names() -> frozenset[str]:
    """The names of the formats in every language: an app may not speak the user's."""
    return frozenset().union(*(_listed(code, "names") for code in available()))


@lru_cache(maxsize=128)
def _listed(code: str, name: str) -> frozenset[str]:
    pack = document(code) if code in available() else {}
    formats = (pack.get("fast") or {}).get("text_formats") or {}

    return frozenset(map(fold, formats.get(name) or ()))
