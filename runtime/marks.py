from __future__ import annotations

import inspect
import re
from collections.abc import Iterable, Iterator
from datetime import datetime
from typing import Protocol

from . import lang as L
from .actions import Action
from .axtree import Snapshot

_WORDS = re.compile(r"\w+")
_POINT_VERBS = ("press", "open", "focus")
_POINT_KEEPS = ("draw", "note", "done")


class Brain(Protocol):
    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
             **kwargs: object) -> Iterator[Action]:
        ...


def folded_words(text: str) -> tuple[str, ...]:
    """The words of a request, folded and stripped of punctuation, as other rules read them."""
    return tuple(_WORDS.findall(L.fold(text)))


def reply_line(text: str, code: str, now: datetime | None = None) -> str | None:
    """The note or erase line a whole request asks for, or None when it asks for something else.

    Args:
        text: The whole request, as it was heard.
        code: The language it was heard in; the other packs are tried too, because a two-word
            request carries no verb for the language to be recognised by.
        now: The clock the placeholders are filled from; tests fix it.
    """
    tokens = folded_words(text)
    if not tokens:
        return None
    clock = now if now is not None else datetime.now()
    for other in _candidates(code):
        line = _reply_in(other, tokens, clock)
        if line is not None:
            return line
    return None


def _candidates(code: str) -> list[str]:
    available = L.available()
    if code not in available:
        return available
    return [code] + [other for other in available if other != code]


def _reply_in(code: str, tokens: tuple[str, ...], now: datetime) -> str | None:
    fast = L.load(code).fast or {}
    fillers = _phrases(fast.get("fillers"))
    for entry in fast.get("replies") or []:
        note = str(entry.get("note") or "")
        if note and any(_is_whole(tokens, phrase, fillers) for phrase in _phrases(entry.get("say"))):
            return _note_line(_fill(note, fast, now))
    if any(_is_whole(tokens, phrase, fillers) for phrase in _phrases(fast.get("erase_words"))):
        return "erase"
    return None


def _phrases(items: Iterable[object] | None) -> list[tuple[str, ...]]:
    found = {folded_words(str(item)) for item in items or ()}
    return sorted((phrase for phrase in found if phrase), key=len, reverse=True)


def _leading(tokens: tuple[str, ...], phrases: list[tuple[str, ...]]) -> int:
    for phrase in phrases:
        if tokens[:len(phrase)] == phrase:
            return len(phrase)
    return 0


def _only_fillers(tokens: tuple[str, ...], fillers: list[tuple[str, ...]]) -> bool:
    while tokens:
        length = _leading(tokens, fillers)
        if not length:
            return False
        tokens = tokens[length:]
    return True


def _is_whole(tokens: tuple[str, ...], phrase: tuple[str, ...], fillers: list[tuple[str, ...]]) -> bool:
    """Whether the request is that phrase and nothing else, fillers and punctuation aside."""
    rest = tokens
    while rest and (length := _leading(rest, fillers)):
        rest = rest[length:]
    return rest[:len(phrase)] == phrase and _only_fillers(rest[len(phrase):], fillers)


def _fill(note: str, fast: dict, now: datetime) -> str:
    """The note with the clock in it, in the pack's language and its way of writing a date."""
    weekdays = fast["weekdays"]
    months = fast["months"]
    formats = fast["replies_format"]
    values = {
        "time": formats["time"].format(hour=f"{now.hour:02d}", minute=f"{now.minute:02d}"),
        "weekday": weekdays[now.weekday()],
        "date": formats["date"].format(day=now.day, month=months[now.month - 1]),
    }
    for name, value in values.items():
        note = note.replace("{" + name + "}", value)
    return note


def _note_line(text: str) -> str:
    return 'note "' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def pointing_actions(action: Action, snap: Snapshot | None, shape: str) -> list[Action]:
    """What a pointing request may do with one proposed action: draw it, note it, or nothing.

    A point, an open or a focus becomes a mark on the element instead of a press. Everything
    that could act on the screen (typing, keys, an app, a page) is dropped, not run.
    """
    if action.verb in _POINT_KEEPS:
        return [action]
    if action.verb not in _POINT_VERBS or action.target is None:
        return []
    label = "" if shape == "highlight" else _element_label(snap, action.target)
    return [Action("draw", target=action.target, shape=shape, text=label or None)]


def _element_label(snap: Snapshot | None, element_id: int) -> str:
    element = snap.get(element_id) if snap is not None else None
    if element is None:
        return ""
    return " ".join((element.label or "").split())


class PointingBrain:
    def __init__(self, brain: Brain, shape: str) -> None:
        self._brain = brain
        self._shape = shape
        self._accepted = set(inspect.signature(brain.plan).parameters)

    def __getattr__(self, name: str) -> object:
        return getattr(self._brain, name)

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
             notes: list[str] | None = None, conversation: object | None = None) -> Iterator[Action]:
        """The brain's plan, with every action it may not take for this request taken out."""
        extra: dict = {}
        if "notes" in self._accepted:
            extra["notes"] = notes
        if "conversation" in self._accepted and conversation is not None:
            extra["conversation"] = conversation
        for action in self._brain.plan(lang, transcript, snap, history, **extra):
            yield from pointing_actions(action, snap, self._shape)
