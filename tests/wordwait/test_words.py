from __future__ import annotations

import pytest

from runtime.actions import ParseError, parse_line
from runtime.wordwait.words import AwaitedWords


@pytest.mark.parametrize("line", ['wait words "parcel" "delivered"', 'wait gone "Loading"', r'wait enabled "Send \"now\""'])
def test_a_wait_for_words_is_read_and_written_the_same(line: str) -> None:
    action = parse_line(line)

    assert action.is_trap and action.awaits_words and not action.awaited and action.seconds is None
    assert parse_line(action.line()) == action and action.line() == line


def test_several_quoted_words_are_the_ones_to_wait_for_and_a_single_text_describes_it() -> None:
    assert parse_line('wait "parcel" "delivered"').line() == 'wait words "parcel" "delivered"'
    assert parse_line('wait "the parcel is delivered"').awaited == "the parcel is delivered"


@pytest.mark.parametrize("line", ["wait words", "wait gone soon", 'wait word "door"', 'wait words "door" now'])
def test_a_wait_for_words_that_names_none_is_no_action(line: str) -> None:
    with pytest.raises(ParseError):
        parse_line(line)


@pytest.mark.parametrize(("asked", "language", "text"), [
    (("parcel", "delivered"), "en", "The PARCEL was Delivered."),
    (("doors", "open"), "en", "The door is opening"),
    (("Bay 4", "ready"), "en", "Bay 4 is ready"),
    (("28.90",), "en", "NLVE 28.90"),
    (("puerta", "abre"), "es", "Se abrió la puerta"),
    (("sesion", "cerrada"), "es", "La sesión está cerrada"),
    (("not", "available"), "en", "The slot is not available"),
])
def test_one_text_has_the_words_whatever_their_case_accents_and_simple_endings(
        asked: tuple[str, ...], language: str, text: str) -> None:
    assert AwaitedWords(asked, language).are_in(text)


@pytest.mark.parametrize(("asked", "text"), [
    (("parcel", "delivered"), "The parcel is weighed before it goes out."),
    (("parcel", "delivered"), "The parcel was not delivered yet"),
    (("bay 4",), "Bay 14 is ready"),
    (("open",), "The opera begins"),
    (("28.90",), "28.9"),
    ((), "Anything"),
    (("...",), "Anything..."),
])
def test_a_text_that_misses_a_word_or_denies_them_is_another_one(asked: tuple[str, ...], text: str) -> None:
    assert not AwaitedWords(asked, "en").are_in(text)
