from __future__ import annotations

import inspect
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from typing import Protocol

from . import lang as L
from .actions import Action
from .snapshot import Snapshot

_WORDS = re.compile(r"\w+")
_POINT_VERBS = ("press", "open", "focus")
_POINT_KEEPS = ("draw", "note", "done")
_GREETING = "greeting"
_PRESENCE = "presence"


class Brain(Protocol):
    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
             **kwargs: object) -> Iterator[Action]:
        ...


@dataclass(frozen=True)
class _ReplyRule:
    note: str
    phrases: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class _GreetingPiece:
    phrase: tuple[str, ...]
    is_core: bool
    response: str


@dataclass(frozen=True)
class _Greeting:
    note: str
    presence_note: str
    pieces_by_first_word: dict[str, tuple[_GreetingPiece, ...]]


@dataclass(frozen=True)
class _ReplyPack:
    fillers: tuple[tuple[str, ...], ...]
    replies: tuple[_ReplyRule, ...]
    greeting: _Greeting | None
    erase_phrases: tuple[tuple[str, ...], ...]
    first_words: frozenset[str]


def folded_words(text: str) -> tuple[str, ...]:
    """The words of a request, folded and stripped of punctuation, as other rules read them."""
    return tuple(_WORDS.findall(L.fold(text)))


def reply_line(text: str, code: str, now: datetime | None = None) -> str | None:
    """Check whole requests in the detected language first, then the other installed packs."""
    tokens = folded_words(text)
    if not tokens:
        return None

    clock = now if now is not None else datetime.now()
    for other in _candidates(code):
        line = _reply_in(other, tokens, clock)
        if line is not None:
            return line

    return None


@cache
def _language_codes() -> tuple[str, ...]:
    return tuple(L.available())


def _candidates(code: str) -> tuple[str, ...]:
    codes = _language_codes()
    return (code, *(other for other in codes if other != code)) if code in codes else codes


@cache
def _reply_pack(code: str) -> _ReplyPack:
    """The phrase material of one language pack, parsed once and keyed only by its code."""
    fast = L.load(code).fast or {}
    fillers = _phrases(fast.get("fillers"))
    replies = tuple(rule for rule in map(_reply_rule, fast.get("replies") or ()) if rule.note)
    greeting = _greeting(fast.get("greeting") or {}, fillers)
    erase = _phrases(fast.get("erase_words"))
    first = {phrase[0] for rule in replies for phrase in rule.phrases}
    first.update(phrase[0] for phrase in fillers + erase)
    if greeting:
        first.update(greeting.pieces_by_first_word)
    return _ReplyPack(fillers, replies, greeting, erase, frozenset(first))


def _reply_rule(entry: dict) -> _ReplyRule:
    return _ReplyRule(str(entry.get("note") or ""), _phrases(entry.get("say")))


def _reply_in(code: str, tokens: tuple[str, ...], now: datetime) -> str | None:
    pack = _reply_pack(code)
    if tokens[0] not in pack.first_words:
        return None
    for rule in pack.replies:
        if any(_is_whole(tokens, phrase, pack.fillers) for phrase in rule.phrases):
            return _note_line(_fill(rule.note, code, now))

    greeting = _greeting_note(pack.greeting, tokens)
    if greeting is not None:
        return _note_line(_fill(greeting, code, now))

    if any(_is_whole(tokens, phrase, pack.fillers) for phrase in pack.erase_phrases):
        return "erase"

    return None


def _phrases(items: Iterable[object] | None) -> tuple[tuple[str, ...], ...]:
    found = {folded_words(str(item)) for item in items or ()}
    return tuple(sorted((phrase for phrase in found if phrase), key=len, reverse=True))


def _leading(tokens: tuple[str, ...], phrases: tuple[tuple[str, ...], ...]) -> int:
    for phrase in phrases:
        if tokens[:len(phrase)] == phrase:
            return len(phrase)
    return 0


def _only_fillers(tokens: tuple[str, ...], fillers: tuple[tuple[str, ...], ...]) -> bool:
    while tokens:
        length = _leading(tokens, fillers)
        if not length:
            return False
        tokens = tokens[length:]
    return True


def _is_whole(tokens: tuple[str, ...], phrase: tuple[str, ...],
              fillers: tuple[tuple[str, ...], ...]) -> bool:
    """Whether the request is that phrase and nothing else, fillers and punctuation aside."""
    rest = tokens
    while rest and (length := _leading(rest, fillers)):
        rest = rest[length:]

    return rest[:len(phrase)] == phrase and _only_fillers(rest[len(phrase):], fillers)


def _greeting(section: dict, fillers: tuple[tuple[str, ...], ...]) -> _Greeting | None:
    note = str(section.get("note") or "")
    if not note:
        return None

    pieces = _greeting_pieces(section) + [_GreetingPiece(phrase, False, _GREETING) for phrase in fillers]
    grouped: dict[str, list[_GreetingPiece]] = {}
    for piece in pieces:
        grouped.setdefault(piece.phrase[0], []).append(piece)

    return _Greeting(note, str(section.get("presence_note") or note),
                     {word: tuple(group) for word, group in grouped.items()})


def _greeting_pieces(section: dict) -> list[_GreetingPiece]:
    """The greeting phrases with whether they are core and which note they select."""
    groups = section.get("parts") or {}
    core = {str(name) for name in section.get("core") or ()}
    presence = str(section.get("presence_group") or "")
    found: dict[tuple[str, ...], _GreetingPiece] = {}
    for name, items in groups.items():
        response = _PRESENCE if str(name) == presence else _GREETING
        for phrase in _phrases(items):
            _add_greeting_piece(found, _GreetingPiece(phrase, str(name) in core, response))
    return list(found.values())


def _add_greeting_piece(found: dict[tuple[str, ...], _GreetingPiece], piece: _GreetingPiece) -> None:
    previous = found.get(piece.phrase)
    if previous is None or (piece.is_core and not previous.is_core):
        found[piece.phrase] = piece


def _greeting_note(greeting: _Greeting | None, tokens: tuple[str, ...]) -> str | None:
    """The greeting note when every word is a greeting piece or filler and one piece is core."""
    if greeting is None:
        return None

    response = _greeting_response(tokens, greeting)
    if response == _PRESENCE:
        return greeting.presence_note
    return greeting.note if response == _GREETING else None


def _greeting_response(tokens: tuple[str, ...], greeting: _Greeting) -> str | None:
    """Which note a complete greeting asks for, or None when the pieces do not cover the request."""
    pending = [(0, False, _GREETING)]
    seen: set[tuple[int, bool, str]] = set()
    responses: set[str] = set()
    while pending:
        state = pending.pop()
        if state in seen:
            continue
        seen.add(state)
        index, has_core, response = state
        if index < len(tokens):
            pending.extend(_next_greeting_states(tokens, state, greeting))
        elif has_core:
            responses.add(response)

    if _PRESENCE in responses:
        return _PRESENCE
    return _GREETING if responses else None


def _next_greeting_states(tokens: tuple[str, ...], state: tuple[int, bool, str],
                          greeting: _Greeting) -> list[tuple[int, bool, str]]:
    index, has_core, response = state
    states: list[tuple[int, bool, str]] = []
    for piece in greeting.pieces_by_first_word.get(tokens[index], ()):
        end = index + len(piece.phrase)
        if tokens[index:end] == piece.phrase:
            asks_presence = piece.response == _PRESENCE or response == _PRESENCE
            states.append((end, has_core or piece.is_core, _PRESENCE if asks_presence else _GREETING))
    return states


def _fill(note: str, code: str, now: datetime) -> str:
    """The note with the clock in it, in the pack's language and its way of writing a date."""
    fast = L.load(code).fast or {}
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
    label = "" if shape == "highlight" or action.start is not None else _element_label(snap, action.target)
    return [Action("draw", target=action.target, shape=shape, start=action.start, text=label or None)]


def _element_label(snap: Snapshot | None, element_id: int) -> str:
    element = snap.get(element_id) if snap is not None else None
    if element is None:
        return ""
    return " ".join((element.label or "").split())


class PointingBrain:
    def __init__(self, brain: Brain, shape: str) -> None:
        self._brain = brain
        self._shape = shape
        parameters = inspect.signature(brain.plan).parameters
        self._accepted = set(parameters)
        self._accepts_extra = any(parameter.kind is inspect.Parameter.VAR_KEYWORD
                                  for parameter in parameters.values())

    def __getattr__(self, name: str) -> object:
        return getattr(self._brain, name)

    def __setattr__(self, name: str, value: object) -> None:
        if name in ("_brain", "_shape", "_accepted", "_accepts_extra"):
            object.__setattr__(self, name, value)
            return
        setattr(self._brain, name, value)

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
             notes: list[str] | None = None, conversation: object | None = None,
             tier: str | None = None, picture: str | None = None) -> Iterator[Action]:
        """The brain's plan, with every action it may not take for this request taken out."""
        extra: dict = {name: value for name, value in
                       (("notes", notes), ("conversation", conversation), ("tier", tier), ("picture", picture))
                       if value is not None and (self._accepts_extra or name in self._accepted)}
        for action in self._brain.plan(lang, transcript, snap, history, **extra):
            yield from pointing_actions(action, snap, self._shape)
