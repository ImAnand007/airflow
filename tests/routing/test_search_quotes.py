from urllib.parse import quote_plus

import pytest

from benchmark.challenges.desktop import router
from runtime.fast import READY
from runtime.quoted import strip_quotation_marks


def google_search(query: str) -> str:
    """The web search action line for a query."""
    return f'open_url "https://www.google.com/search?q={quote_plus(query)}"'


@pytest.mark.parametrize(("language", "command", "query"), [
    ("en", 'search for "cats", please', "cats"),
    ("es", 'buscá "gatos", por favor', "gatos"),
    ("en", "search for 'cats', please", "cats"),
    ("es", "buscá «gatos», por favor", "gatos"),
    ("en", "search for “cats”, please", "cats"),
])
def test_punctuation_after_a_quoted_search_does_not_leak_its_closing_mark(
        language: str, command: str, query: str) -> None:
    step, = router(language).parse(command, language, final=True)

    assert (step.status, step.line) == (READY, google_search(query))


@pytest.mark.parametrize(("language", "command", "query"), [
    ("en", 'search for "The Cat\'s Hat"', "The Cat's Hat"),
    ("en", 'search for "don\'t stop believing"', "don't stop believing"),
    ("en", 'search for "James\' book"', "James' book"),
    ("en", 'search for "cats, dogs and birds"', "cats, dogs and birds"),
    ("es", 'buscá "El gato de O\'Brien"', "El gato de O'Brien"),
    ("es", 'buscá "gatos, perros y aves"', "gatos, perros y aves"),
    ("es", "buscá «café de O'Brien»", "café de O'Brien"),
])
def test_quoted_searches_keep_internal_apostrophes_and_punctuation(
        language: str, command: str, query: str) -> None:
    step, = router(language).parse(command, language, final=True)

    assert (step.status, step.line) == (READY, google_search(query))


@pytest.mark.parametrize(("language", "command", "query"), [
    ("en", "search for cats, please", "cats"),
    ("es", "buscá gatos, por favor", "gatos"),
    ("en", "search for red, green, blue", "red, green, blue"),
    ("es", "buscá rojo, verde, azul", "rojo, verde, azul"),
])
def test_unquoted_searches_keep_their_ordinary_punctuation(
        language: str, command: str, query: str) -> None:
    step, = router(language).parse(command, language, final=True)

    assert (step.status, step.line) == (READY, google_search(query))


@pytest.mark.parametrize(("words", "expected"), [
    (['"cats",', "please"], ["cats,", "please"]),
    (['"cats."'], ["cats."]),
    (['"cats!"'], ["cats!"]),
    (["«gatos»;", "por", "favor"], ["gatos;", "por", "favor"]),
    (["“cats”,", "please"], ["cats,", "please"]),
    (["'cats',", "please"], ["cats,", "please"]),
    (['"cats'], ["cats"]),
])
def test_strip_quotation_marks_removes_only_span_marks_around_punctuation(
        words: list[str], expected: list[str]) -> None:
    assert strip_quotation_marks(words) == expected


@pytest.mark.parametrize(("words", "expected"), [
    (['"O\'Brien"'], ["O'Brien"]),
    (['"don\'t"', '"stop"'], ["don't", "stop"]),
    (['"dogs\'"'], ["dogs'"]),
    (['"James\'', 'book"'], ["James'", "book"]),
    (["'The", "Cat's", "Hat'"], ["The", "Cat's", "Hat"]),
    (['"cats,', 'dogs!"'], ["cats,", "dogs!"]),
    (["O'Brien", "doesn't", "dogs'"], ["O'Brien", "doesn't", "dogs'"]),
    (["cats,", "please"], ["cats,", "please"]),
    ([], []),
])
def test_strip_quotation_marks_keeps_apostrophes_and_punctuation_inside_spans(
        words: list[str], expected: list[str]) -> None:
    assert strip_quotation_marks(words) == expected
