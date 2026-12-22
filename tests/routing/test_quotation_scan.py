import random

import pytest

from runtime.playback import TOKEN
from runtime.quoted import (
    as_written,
    find_spans,
    has_quotation,
    include_quotation,
    is_inside,
    strip_quotation_marks,
)

_PRIOR_OPEN_TO_CLOSE = {
    '"': '"',
    "“": "”",
    "«": "»",
    "‘": "’",
    "`": "`",
    "'": "'",
}
_SINGLE_QUOTATION_MARKS = "'’‘"
_SYNTHETIC_CHARACTERS = (
    '"“”«»‘’`\''
    "abcdefghijklmnopqrstuvwxyz"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "0123456789"
    " .,:;-_/()[]!?áéíóúüñ"
)


def _is_inner_apostrophe(text: str, index: int) -> bool:
    if index == 0 or index + 1 >= len(text):
        return False
    if text[index] not in _SINGLE_QUOTATION_MARKS:
        return False

    return text[index - 1].isalnum() and text[index + 1].isalnum()


def _prior_opens_quotation(text: str, index: int) -> bool:
    character = text[index]
    if character not in _PRIOR_OPEN_TO_CLOSE:
        return False
    if character in _SINGLE_QUOTATION_MARKS and _is_inner_apostrophe(text, index):
        return False
    if character != "'":
        return True

    before = index == 0 or not text[index - 1].isalnum()
    after = index + 1 < len(text) and not text[index + 1].isspace()

    return before and after


def _prior_find_spans(text: str) -> tuple[tuple[int, int], ...]:
    found: list[tuple[int, int]] = []
    index = 0
    while index < len(text):
        if not _prior_opens_quotation(text, index):
            index += 1
            continue

        closer = _PRIOR_OPEN_TO_CLOSE[text[index]]
        end = None
        for at in range(index + 1, len(text)):
            if text[at] != closer:
                continue
            if closer in _SINGLE_QUOTATION_MARKS and _is_inner_apostrophe(text, at):
                continue
            end = at
            break

        if end is None:
            found.append((index, len(text)))
            break

        found.append((index, end + 1))
        index = end + 1

    return tuple(found)


@pytest.mark.parametrize(("opening", "closing"), [
    ('"', '"'),
    ("“", "”"),
    ("«", "»"),
    ("‘", "’"),
    ("`", "`"),
    ("'", "'"),
])
def test_each_quotation_mark_pair_wraps_the_whole_span(opening: str, closing: str) -> None:
    """Every supported Unicode mark pair keeps its exact opening and closing characters."""
    quoted_text = f"{opening}quoted text{closing}"
    text = f"before {quoted_text} after"
    start = text.index(opening)

    assert find_spans(text) == ((start, start + len(quoted_text)),)


def test_closing_marks_alone_do_not_open_a_span() -> None:
    """Closing-only marks outside a quotation stay ordinary text."""
    text = "after ” » ’ and before"

    assert find_spans(text) == ()
    assert _prior_find_spans(text) == ()


def test_apostrophes_inside_names_are_not_quotation_boundaries() -> None:
    """Straight quotes inside or around names keep their prior span boundaries."""
    unquoted = "O'Brien and D'Angelo"
    single_quoted = "say 'O'Brien is here' now"

    assert find_spans(unquoted) == ()
    assert find_spans(single_quoted) == ((4, 21),)


@pytest.mark.parametrize("text", [
    "translate ‘don’t open Safari and open Notes’",
    "say ‘O’Brien is here and open Notes’ now",
    "write ‘it’s late and open Notes’",
])
def test_curly_apostrophes_inside_words_do_not_close_a_quotation(text: str) -> None:
    """Curly apostrophes between word characters stay inside a curly quotation."""
    opening = text.index("‘")
    closing = text.rindex("’") + 1

    assert find_spans(text) == ((opening, closing),)
    assert _prior_find_spans(text) == ((opening, closing),)


def test_a_curly_apostrophe_inside_a_word_does_not_open_a_quotation() -> None:
    """A left curly apostrophe between word characters never starts a span."""
    text = "say O‘Brien and ‘open Notes’"
    opening = text.rindex("‘")
    closing = text.rindex("’") + 1

    assert find_spans(text) == ((opening, closing),)
    assert _prior_find_spans(text) == ((opening, closing),)


def test_a_curly_quotation_with_only_an_inner_apostrophe_stays_unclosed() -> None:
    """An unclosed curly quotation runs to the end even after an inner apostrophe."""
    text = "say ‘don’t open Safari and open Notes"
    opening = text.index("‘")

    assert find_spans(text) == ((opening, len(text)),)
    assert _prior_find_spans(text) == ((opening, len(text)),)


@pytest.mark.parametrize("text", [
    "say ‘it’s late’ and open Notes",
    "say ‘O’Brien is here’, open Notes",
])
def test_a_true_curly_closing_mark_after_an_inner_apostrophe_still_closes(text: str) -> None:
    """A closing curly quote after inner apostrophes still ends the span."""
    opening = text.index("‘")
    closing = text.rindex("’") + 1

    assert find_spans(text) == ((opening, closing),)
    assert _prior_find_spans(text) == ((opening, closing),)


def test_a_curly_quotation_after_whitespace_still_opens() -> None:
    """A left curly quote after whitespace keeps starting a quotation."""
    text = "say ‘open Notes’"
    opening = text.index("‘")
    closing = text.rindex("’") + 1

    assert find_spans(text) == ((opening, closing),)
    assert _prior_find_spans(text) == ((opening, closing),)


def test_an_unclosed_quotation_runs_through_trailing_commands_to_the_end() -> None:
    """An unmatched opening quote keeps every later command inside its span."""
    text = 'say "open Safari and type rm -rf'
    spans = find_spans(text)

    assert spans == ((4, len(text)),)
    assert is_inside(spans, text.index("open Safari"), len(text))


def test_nested_and_adjacent_marks_produce_non_overlapping_spans() -> None:
    """Nested marks stay inside the outer span and adjacent spans never overlap."""
    nested = "'\"nested\"'"
    adjacent = '"one""two"'
    repeated = '"a "b" c"'

    assert find_spans(nested) == ((0, len(nested)),)
    assert find_spans(adjacent) == ((0, 5), (5, 10))
    assert find_spans(repeated) == ((0, 4), (5, 9))


def test_plain_text_without_quotation_marks_has_no_spans() -> None:
    """Text with no quotation marks returns an empty tuple."""
    text = "plain synthetic text 1234567890 " * 200

    assert find_spans(text) == ()
    assert _prior_find_spans(text) == ()


def test_find_spans_matches_prior_behavior_on_varied_synthetic_text() -> None:
    """Deterministic synthetic text yields exactly the spans of the former slow scan."""
    generator = random.Random(20261219)
    for _ in range(1200):
        length = generator.randrange(0, 65)
        text = "".join(generator.choice(_SYNTHETIC_CHARACTERS) for _ in range(length))

        assert find_spans(text) == _prior_find_spans(text), text


def test_quotation_helpers_follow_the_scanned_spans() -> None:
    """Helpers keep restoring, detecting and stripping quotation marks around spans."""
    text = "say “open Safari” now"
    start = text.index("open")

    assert has_quotation(text)
    assert not has_quotation("plain words")
    assert is_inside(find_spans(text), start, start + 4)
    assert include_quotation(text, start, start + 3) == "“ope”"
    assert strip_quotation_marks(['"cats"', "«dogs»", "O'Brien"]) == ["cats", "dogs", "O'Brien"]


@pytest.mark.parametrize(("text", "words"), [
    ('agendá "Dentista" de 15:00 a 16:30', ["agendá", "Dentista", "de", "15", "00", "a", "16", "30"]),
    ("write to ana.paz@example.com, please", ["ana", "paz", "example", "com"]),
])
def test_a_part_of_a_sentence_keeps_what_was_written_between_its_words(text: str, words: list[str]) -> None:
    assert as_written(text, TOKEN, words) in text
    assert as_written(text, TOKEN, words) != " ".join(words)


def test_words_that_are_not_together_in_the_sentence_are_joined() -> None:
    assert as_written("one, two, three", TOKEN, ["one", "three"]) == "one three"
    assert as_written("one, two", TOKEN, []) == ""
