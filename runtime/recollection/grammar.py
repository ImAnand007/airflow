from __future__ import annotations

from .commands import parse_tokens
from .pack import Pack, load_pack
from .schema import Command
from .value import Utterance, has_sentence_break, read
from .words import Phrase, has_break, has_quotes, is_partial_of, occurs_in
from .words import starts_with, strip_leading, words


def _safe_pack(language: str) -> Pack | None:
    try:
        return load_pack(language)
    except ValueError:
        return None


def _without_fillers(text: str, pack: Pack) -> Utterance:
    utterance = read(text)
    remaining = strip_leading(utterance.words, pack.fillers)

    return utterance.drop(len(utterance.tokens) - len(remaining))


def _occurs_in_any(tokens: Phrase, phrases: tuple[Phrase, ...]) -> bool:
    return any(occurs_in(tokens, phrase) for phrase in phrases)


def parse(text: str, language: str) -> Command | None:
    """A recollection command from one whole utterance, or None when it is not one.

    Args:
        text: What the user said, for example "remember that project code is maple".
        language: The language whose phrases are read.

    Returns:
        The command, or None for malformed, negated, quoted or multi-command text.
    """
    pack = _safe_pack(language)
    if pack is None or not isinstance(text, str):
        return None
    if has_quotes(text) or has_break(text) or has_sentence_break(text):
        return None

    utterance = _without_fillers(text, pack)
    tokens = utterance.words
    if not tokens or any(token in pack.negations for token in tokens):
        return None
    if _occurs_in_any(tokens, pack.exclusions) or _occurs_in_any(tokens, pack.clause_joiners):
        return None

    return parse_tokens(utterance, pack)


def _without_negation_prefix(tokens: Phrase, pack: Pack) -> Phrase:
    remaining = tokens
    while remaining and (remaining[0] in pack.negations or remaining[0] in pack.negation_leads):
        remaining = remaining[1:]

    return remaining


def _operation_phrases(pack: Pack) -> tuple[Phrase, ...]:
    return (
        *pack.remember_openers, *pack.edit_openers, *pack.ask_openers,
        *pack.forget_prefixes, *pack.clear_phrases,
    )


def _prefixes_operation(tokens: Phrase, pack: Pack) -> bool:
    return any(starts_with(tokens, phrase) or is_partial_of(tokens, phrase)
               for phrase in _operation_phrases(pack))


def _starts_operation(tokens: Phrase, pack: Pack) -> bool:
    return any(starts_with(tokens, phrase) for phrase in _operation_phrases(pack))


def is_explicit_memory(text: str, language: str) -> bool:
    """Whether a final utterance starts a complete memory command phrase.

    Args:
        text: A final transcript.
        language: The language whose phrases are read.

    Returns:
        True when the utterance starts a memory phrase, even malformed, negated or compound.
    """
    pack = _safe_pack(language)
    if pack is None or not isinstance(text, str) or not text.strip():
        return False

    tokens = strip_leading(words(text), pack.fillers)
    if not tokens or _occurs_in_any(tokens, pack.exclusions):
        return False

    candidates = (tokens, _without_negation_prefix(tokens, pack))

    return any(candidate and _starts_operation(candidate, pack) for candidate in candidates)


def is_prefix(text: str, language: str) -> bool:
    """Whether the utterance is a whole or incomplete recollection command.

    Args:
        text: A full or partial transcript.
        language: The language whose phrases are read.

    Returns:
        True when drafts and partial actions must not run for it.
    """
    pack = _safe_pack(language)
    if pack is None or not isinstance(text, str) or not text.strip():
        return False

    tokens = strip_leading(words(text), pack.fillers)
    if not tokens or _occurs_in_any(tokens, pack.exclusions):
        return False

    candidates = (tokens, _without_negation_prefix(tokens, pack))

    return any(candidate and _prefixes_operation(candidate, pack) for candidate in candidates)
