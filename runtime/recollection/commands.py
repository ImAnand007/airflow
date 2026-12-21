from __future__ import annotations

from dataclasses import dataclass

from .enums import CommandKind
from .limits import MAX_KEY_CHARACTERS, MAX_VALUE_CHARACTERS
from .pack import Pack
from .schema import Command
from .value import Utterance
from .words import Phrase, matching_end, matching_start, occurs_in


@dataclass(frozen=True)
class _Split:
    key: Utterance
    value: Utterance
    raw_value: str


def _after_opener(utterance: Utterance, openers: tuple[Phrase, ...]) -> Utterance | None:
    matched = matching_start(utterance.words, openers)
    if matched is None:
        return None

    remaining = utterance.drop(matched[1])

    return remaining if remaining.tokens else None


def _has_marker(tokens: Phrase, pack: Pack) -> bool:
    return any(occurs_in(tokens, marker) for marker in pack.markers)


def _has_joiner(tokens: Phrase, joiners: tuple[Phrase, ...]) -> bool:
    return any(occurs_in(tokens, joiner) for joiner in joiners)


def _split_join(utterance: Utterance, joiners: tuple[Phrase, ...]) -> _Split | None:
    tokens = utterance.words
    for position in range(1, len(tokens)):
        matched = matching_start(tokens[position:], joiners)
        if matched is None:
            continue
        joiner_end = position + matched[1]
        if joiner_end < len(tokens):
            raw_value = utterance.raw_after(joiner_end - 1)

            return _Split(utterance.take(0, position), utterance.take(joiner_end, len(tokens)),
                          raw_value)

    return None


def _key(tokens: Phrase, pack: Pack) -> str | None:
    start = 0
    while start < len(tokens) and tokens[start] in pack.articles:
        start += 1

    remaining = tokens[start:]
    if not remaining or _has_marker(remaining, pack):
        return None
    if len(remaining) == 1 and remaining[0] in pack.non_keys:
        return None

    key = " ".join(remaining)

    return key if len(key) <= MAX_KEY_CHARACTERS else None


def _value(tokens: Phrase, raw_value: str, pack: Pack,
           joiners: tuple[Phrase, ...]) -> str | None:
    if not tokens or _has_marker(tokens, pack) or _has_joiner(tokens, joiners):
        return None

    return raw_value if 0 < len(raw_value) <= MAX_VALUE_CHARACTERS else None


def _key_and_value(split: _Split, pack: Pack,
                   joiners: tuple[Phrase, ...]) -> tuple[str, str] | None:
    key = _key(split.key.words, pack)
    value = _value(split.value.words, split.raw_value, pack, joiners)
    if key is None or value is None:
        return None

    return key, value


def _remember(utterance: Utterance, pack: Pack) -> Command | None:
    rest = _after_opener(utterance, pack.remember_openers)
    if rest is None:
        return None

    split = _split_join(rest, pack.remember_joiners)
    if split is None:
        return None

    pair = _key_and_value(split, pack, pack.remember_joiners)
    if pair is None:
        return None

    return Command(CommandKind.REMEMBER, key=pair[0], value=pair[1])


def _edit(utterance: Utterance, pack: Pack) -> Command | None:
    rest = _after_opener(utterance, pack.edit_openers)
    if rest is None:
        return None

    split = _split_join(rest, pack.edit_joiners)
    if split is None:
        return None

    pair = _key_and_value(split, pack, pack.edit_joiners)
    if pair is None:
        return None

    return Command(CommandKind.EDIT, key=pair[0], value=pair[1])


def _ask(utterance: Utterance, pack: Pack) -> Command | None:
    rest = _after_opener(utterance, pack.ask_openers)
    if rest is None:
        return None

    key = _key(rest.words, pack)
    if key is None:
        return None

    return Command(CommandKind.ASK, key=key)


def _forget(utterance: Utterance, pack: Pack) -> Command | None:
    rest = _after_opener(utterance, pack.forget_prefixes)
    if rest is None:
        return None

    suffix = matching_end(rest.words, pack.forget_suffixes)
    remaining = rest.take(0, len(rest.tokens) - suffix[1]) if suffix is not None else rest
    key = _key(remaining.words, pack)
    if key is None:
        return None

    return Command(CommandKind.FORGET, key=key)


def _clear(utterance: Utterance, pack: Pack) -> Command | None:
    if any(utterance.words == phrase for phrase in pack.clear_phrases):
        return Command(CommandKind.CLEAR)

    return None


def parse_tokens(utterance: Utterance, pack: Pack) -> Command | None:
    """A command from the written tokens of one complete utterance."""
    for handler in (_clear, _forget, _remember, _edit, _ask):
        command = handler(utterance, pack)
        if command is not None:
            return command

    return None
