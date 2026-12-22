from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from itertools import product

Words = tuple[str, ...]
_PIECE = re.compile(r"\s*(?:<(\w+)>|([\[\]()|])|([^\s\[\]()|<>]+))")
_GROUP = re.compile(r"(\([^()]*\))")
_CLOSING = {"[": "]", "(": ")"}


@dataclass(frozen=True)
class Reach:
    ends: frozenset[int]                # where in the words what matched so far can end
    can_go_on: bool = False             # the words ran out in the middle of it


@dataclass(frozen=True)
class Choice:
    options: tuple[Sequence_, ...]
    is_optional: bool = False


@dataclass(frozen=True)
class Phrases:
    phrases: tuple[Words, ...]


Item = Choice | Phrases
Sequence_ = tuple[Item, ...]


def parse(pattern: str, lists: Mapping[str, tuple[Words, ...]], split: Callable[[str], Words]) -> Sequence_:
    """Read one written pattern: `<name>` is any phrase of a list, `[a|b]` may be missing and `(a|b)` is one of them.

    Args:
        pattern: The pattern as the language pack writes it.
        lists: The phrases of every named list.
        split: How a text is turned into the words that count; one that says nothing gives none.

    Raises:
        ValueError: A bracket is not closed, or a list does not exist.
    """
    pieces = [match for match in _PIECE.finditer(pattern)]
    options, position = _options(pieces, 0, "", lists, split)
    if position != len(pieces) or len(options) != 1:
        raise ValueError(f"invalid spoken pattern: {pattern!r}")

    return options[0]


def _options(pieces: Sequence[re.Match[str]], position: int, closing: str, lists: Mapping[str, tuple[Words, ...]],
             split: Callable[[str], Words]) -> tuple[list[Sequence_], int]:
    options: list[Sequence_] = []
    items: list[Item] = []
    while position < len(pieces):
        name, mark, word = pieces[position].groups()
        position += 1
        if name:
            if name not in lists:
                raise ValueError(f"unknown list of words: {name}")
            items.append(Phrases(lists[name]))
        elif word:
            words = split(word)
            items.extend([Phrases((words,))] if words else [])
        elif mark in _CLOSING:
            inside, position = _options(pieces, position, _CLOSING[mark], lists, split)
            items.append(Choice(tuple(inside), is_optional=mark == "["))
        elif mark == "|" and closing:
            options.append(tuple(items))
            items = []
        elif mark == closing:
            return [*options, tuple(items)], position
        else:
            raise ValueError(f"unexpected {mark!r} in a spoken pattern")

    if closing:
        raise ValueError(f"a spoken pattern lacks {closing!r}")

    return [tuple(items)], position


def every_wording(phrase: str) -> list[str]:
    """Every phrase that "find {text} on (this|the) page" stands for: one without groups is itself."""
    parts = [part[1:-1].split("|") if part.startswith("(") else [part] for part in _GROUP.split(phrase) if part]

    return ["".join(choice) for choice in product(*parts)]


def first_words(sequence: Sequence_) -> frozenset[str]:
    """Every word this pattern can begin with."""
    found: set[str] = set()
    for item in sequence:
        if isinstance(item, Phrases):
            return frozenset(found | {phrase[0] for phrase in item.phrases})
        found.update(*(first_words(option) for option in item.options))
        if not item.is_optional:
            break

    return frozenset(found)


def reach(sequence: Sequence_, words: Words, starts: frozenset[int] = frozenset((0,))) -> Reach:
    """How far into the words this pattern can go from each start."""
    can_go_on = False
    for item in sequence:
        step = _phrases_reach(item, words, starts) if isinstance(item, Phrases) else _choice_reach(item, words, starts)
        can_go_on = can_go_on or step.can_go_on
        starts = step.ends
        if not starts:
            break

    return Reach(starts, can_go_on)


def _choice_reach(choice: Choice, words: Words, starts: frozenset[int]) -> Reach:
    reached = [reach(option, words, starts) for option in choice.options]
    ends = frozenset.union(*(one.ends for one in reached))

    return Reach(ends | starts if choice.is_optional else ends, any(one.can_go_on for one in reached))


def _phrases_reach(item: Phrases, words: Words, starts: frozenset[int]) -> Reach:
    ends: set[int] = set()
    can_go_on = False
    for start in starts:
        left = words[start:]
        ends.update(start + len(phrase) for phrase in item.phrases if left[:len(phrase)] == phrase)
        can_go_on = can_go_on or any(len(phrase) > len(left) and phrase[:len(left)] == left for phrase in item.phrases)

    return Reach(frozenset(ends), can_go_on)
