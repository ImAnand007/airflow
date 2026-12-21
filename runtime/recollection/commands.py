from __future__ import annotations

from .enums import CommandKind
from .limits import MAX_KEY_CHARACTERS, MAX_VALUE_CHARACTERS
from .pack import Pack
from .schema import Command
from .words import Phrase, matching_end, matching_start, occurs_in


def _after_opener(tokens: Phrase, openers: tuple[Phrase, ...]) -> Phrase | None:
    matched = matching_start(tokens, openers)
    if matched is None:
        return None

    remaining = tokens[matched[1]:]

    return remaining or None


def _has_marker(tokens: Phrase, pack: Pack) -> bool:
    return any(occurs_in(tokens, marker) for marker in pack.markers)


def _has_joiner(tokens: Phrase, joiners: tuple[Phrase, ...]) -> bool:
    return any(occurs_in(tokens, joiner) for joiner in joiners)


def _split_join(tokens: Phrase, joiners: tuple[Phrase, ...]) -> tuple[Phrase, Phrase] | None:
    for position in range(1, len(tokens)):
        matched = matching_start(tokens[position:], joiners)
        if matched is not None and position + matched[1] < len(tokens):
            return tokens[:position], tokens[position + matched[1]:]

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


def _value(tokens: Phrase, pack: Pack, joiners: tuple[Phrase, ...]) -> str | None:
    if not tokens or _has_marker(tokens, pack) or _has_joiner(tokens, joiners):
        return None

    value = " ".join(tokens)

    return value if len(value) <= MAX_VALUE_CHARACTERS else None


def _key_and_value(key_tokens: Phrase, value_tokens: Phrase, pack: Pack,
                   value_joiners: tuple[Phrase, ...]) -> tuple[str, str] | None:
    key = _key(key_tokens, pack)
    value = _value(value_tokens, pack, value_joiners)
    if key is None or value is None:
        return None

    return key, value


def _remember(tokens: Phrase, pack: Pack) -> Command | None:
    rest = _after_opener(tokens, pack.remember_openers)
    if rest is None:
        return None

    split = _split_join(rest, pack.remember_joiners)
    if split is None:
        return None

    pair = _key_and_value(*split, pack, pack.remember_joiners)
    if pair is None:
        return None

    return Command(CommandKind.REMEMBER, key=pair[0], value=pair[1])


def _edit(tokens: Phrase, pack: Pack) -> Command | None:
    rest = _after_opener(tokens, pack.edit_openers)
    if rest is None:
        return None

    split = _split_join(rest, pack.edit_joiners)
    if split is None:
        return None

    pair = _key_and_value(*split, pack, pack.edit_joiners)
    if pair is None:
        return None

    return Command(CommandKind.EDIT, key=pair[0], value=pair[1])


def _ask(tokens: Phrase, pack: Pack) -> Command | None:
    rest = _after_opener(tokens, pack.ask_openers)
    if rest is None:
        return None

    key = _key(rest, pack)
    if key is None:
        return None

    return Command(CommandKind.ASK, key=key)


def _forget(tokens: Phrase, pack: Pack) -> Command | None:
    rest = _after_opener(tokens, pack.forget_prefixes)
    if rest is None:
        return None

    suffix = matching_end(rest, pack.forget_suffixes)
    remaining = rest[:-suffix[1]] if suffix is not None else rest
    key = _key(remaining, pack)
    if key is None:
        return None

    return Command(CommandKind.FORGET, key=key)


def _clear(tokens: Phrase, pack: Pack) -> Command | None:
    if any(tokens == phrase for phrase in pack.clear_phrases):
        return Command(CommandKind.CLEAR)

    return None


def parse_tokens(tokens: Phrase, pack: Pack) -> Command | None:
    """A command from the stripped tokens of one complete utterance."""
    for handler in (_clear, _forget, _remember, _edit, _ask):
        command = handler(tokens, pack)
        if command is not None:
            return command

    return None
