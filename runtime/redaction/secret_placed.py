from __future__ import annotations

from dataclasses import dataclass

from .. import lang as L
from .secret_tokens import TRAILING_PUNCTUATION, Found, Masking, has_placeholder, is_quoted, is_word, match_term

MAXIMUM_VALUE_WORDS = 4
MAXIMUM_NAME_WORDS = 1
CLAUSE_ENDS = ".,;!?"


@dataclass(frozen=True)
class Placed:
    """A value said together with its password field; `found` is None when it is masked already."""

    start: int
    next_index: int
    found: Found | None


@dataclass(frozen=True)
class _Field:
    end: int
    has_field_word: bool
    is_ambiguous: bool


def find_placed(context: Masking, index: int) -> Placed | None:
    """The value a request types into a password field, when the words at the index say exactly that."""
    words = context.vocabulary
    token = context.tokens[index].group()
    if is_word(token, words.entry_verbs) or is_word(token, words.conjunctions):
        return _value_then_field(context, index)
    if is_word(token, words.placements):
        return _field_then_value(context, index)

    return None


def _value_then_field(context: Masking, index: int) -> Placed | None:
    placement = _placement_after_value(context, index + 1)
    if placement is None:
        return None

    field = _field(context, placement + 1)
    if field is None or not _ends_clause(context, field.end, field):
        return None
    if not _is_value(context, index + 1, placement, field):
        return None

    return _placed(context, index, (index + 1, placement), _with_confirmation(context, field.end))


def _field_then_value(context: Masking, index: int) -> Placed | None:
    field = _field(context, index + 1)
    if field is None or field.end + 1 >= len(context.tokens):
        return None
    if not is_word(context.tokens[field.end].group(), context.vocabulary.entry_verbs):
        return None

    value = field.end + 1
    if not _is_value(context, value, value + 1, field) or not _ends_clause(context, value + 1, field):
        return None

    return _placed(context, index, (value, value + 1), value + 1)


def _placement_after_value(context: Masking, start: int) -> int | None:
    for index in range(start + 1, min(start + MAXIMUM_VALUE_WORDS + 1, len(context.tokens))):
        if is_word(context.tokens[index].group(), context.vocabulary.placements):
            return index

    return None


def _is_value(context: Masking, start: int, end: int, field: _Field) -> bool:
    words = context.vocabulary
    tokens = [match.group() for match in context.tokens[start:end]]
    if len(tokens) == 1 and has_placeholder(tokens[0]):
        return True
    if len(tokens) > 1 and not field.has_field_word:
        return False
    if field.is_ambiguous and not field.has_field_word and not any(letter.isdigit() for letter in tokens[0]):
        return False

    never_value = words.breaks | words.owners | words.nonvalues | words.entry_verbs | words.placements | words.verbs
    return not any(is_word(token, never_value) or has_placeholder(token) or match_term(context, start + offset)
                   for offset, token in enumerate(tokens))


def _field(context: Masking, start: int) -> _Field | None:
    """The password field named from the start: "the password field", "el campo de contraseña", "the password"."""
    words = context.vocabulary
    index = _skip(context, start, words.owners)
    if index < len(context.tokens) and is_word(context.tokens[index].group(), words.field_words):
        term = _term(context, _skip(context, index + 1, words.for_words | words.owners))
        return None if term is None else _Field(term[0], True, term[1])

    for name_words in range(MAXIMUM_NAME_WORDS + 1):
        term = _term(context, index + name_words)
        if term is None:
            continue
        end, is_ambiguous = term
        if end < len(context.tokens) and is_word(context.tokens[end].group(), words.field_words):
            return _Field(end + 1, True, is_ambiguous)
        return _Field(end, False, is_ambiguous) if name_words == 0 else None

    return None


def _term(context: Masking, index: int) -> tuple[int, bool] | None:
    if index >= len(context.tokens):
        return None

    match = match_term(context, index)
    if match is None or match[1]:                    # "password: x" announces its value by itself
        return None

    first = L.fold(context.tokens[index].group().rstrip(TRAILING_PUNCTUATION))
    return match[0] + 1, first in context.vocabulary.ambiguous_terms


def _ends_clause(context: Masking, end: int, field: _Field) -> bool:
    """Whether nothing that may be a value follows: when in doubt the wider rules hide the rest."""
    if end >= len(context.tokens) or context.tokens[end - 1].group()[-1] in CLAUSE_ENDS:
        return True
    words = context.vocabulary
    endings = words.breaks | words.nonvalues if field.has_field_word else words.breaks

    return is_word(context.tokens[end].group(), endings)


def _with_confirmation(context: Masking, end: int) -> int:
    """Past "and in the confirm password field", which takes the same value."""
    words = context.vocabulary
    if end + 1 >= len(context.tokens) or not is_word(context.tokens[end].group(), words.conjunctions):
        return end
    if not is_word(context.tokens[end + 1].group(), words.placements):
        return end

    field = _field(context, end + 2)
    is_next_value = field is not None and any(
        is_word(match.group(), words.entry_verbs) for match in context.tokens[field.end:field.end + 1])

    return end if field is None or is_next_value else field.end


def _skip(context: Masking, index: int, words: frozenset[str]) -> int:
    while index < len(context.tokens) and is_word(context.tokens[index].group(), words):
        index += 1

    return index


def _placed(context: Masking, index: int, value: tuple[int, int], next_index: int) -> Placed:
    start = context.tokens[value[0]].start()
    text = context.text[start:context.tokens[value[1] - 1].end()]
    if has_placeholder(text):
        return Placed(index, next_index, None)

    said = text if is_quoted(text) else text.rstrip(TRAILING_PUNCTUATION)
    offset = 1 if is_quoted(said) else 0
    found = Found(said[offset:len(said) - offset], start + offset, start + len(said) - offset, next_index)

    return Placed(index, next_index, found)
