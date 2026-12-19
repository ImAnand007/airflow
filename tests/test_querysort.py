from urllib.parse import quote_plus

import pytest

from runtime.fast import BRAIN, READY, Router

SEARCH_PREFIX = 'open_url "https://www.google.com/search?q='


def router() -> Router:
    """Build a router on fake apps and no browser lookup."""
    rules = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)
    rules.browser_path = lambda: None

    return rules


def search_line(query: str) -> str:
    """The web search action line for a query."""
    return f'{SEARCH_PREFIX}{quote_plus(query)}"'


@pytest.mark.parametrize(("text", "code", "expected_order"), [
    ("buscá zapatillas en Mercado Libre y ordená por menor precio", "es",
     '_OrderId_PRICE_NoIndex_True"'),
    ("buscá zapatillas en Mercado Libre y ordená por mayor precio", "es",
     '_OrderId_PRICE*DESC_NoIndex_True"'),
    ("search eBay for mechanical keyboard and sort by lowest price", "en", '&_sop=15"'),
    ("search eBay for mechanical keyboard and sort by highest price", "en", '&_sop=16"'),
])
def test_search_and_sort_in_one_sentence_is_two_ready_steps(
        text: str, code: str, expected_order: str) -> None:
    """A search conjunction before a positive sort command yields both addresses."""
    steps = router().parse(text, code, final=True)

    assert [step.status for step in steps] == [READY, READY]
    assert steps[-1].line.endswith(expected_order)


def test_a_quoted_search_query_still_splits_a_real_sort_command() -> None:
    """Quoting the search subject leaves the sort command after the conjunction outside it."""
    steps = router().parse(
        'buscá "zapatillas" en Mercado Libre y ordená por menor precio', "es", final=True)

    assert [step.status for step in steps] == [READY, READY]
    assert steps[-1].line.endswith('_OrderId_PRICE_NoIndex_True"')


@pytest.mark.parametrize(("text", "code", "query"), [
    ('buscá "zapatillas y ordená por menor precio"', "es", "zapatillas y ordená por menor precio"),
    ('search for "shoes and sort by lowest price"', "en", "shoes and sort by lowest price"),
])
def test_a_quoted_search_with_sort_words_stays_one_search(
        text: str, code: str, query: str) -> None:
    """Sort words inside a quoted query stay content and never become an action."""
    steps = router().parse(text, code, final=True)

    assert [(step.status, step.line) for step in steps] == [(READY, search_line(query))]


@pytest.mark.parametrize(("text", "code", "query"), [
    ("buscá cómo ordenar zapatillas por menor precio y calidad", "es",
     "cómo ordenar zapatillas por menor precio y calidad"),
    ("search for how to sort shoes by lowest price and filter by brand", "en",
     "how to sort shoes by lowest price and filter by brand"),
])
def test_an_educational_search_about_sorting_stays_one_search(
        text: str, code: str, query: str) -> None:
    """A how-to question about sorting never turns its sort words into commands."""
    steps = router().parse(text, code, final=True)

    assert [(step.status, step.line) for step in steps] == [(READY, search_line(query))]


@pytest.mark.parametrize(("text", "code", "query"), [
    ("buscá zapatillas y ordená por nombre", "es", "zapatillas"),
    ("search for shoes and sort by name", "en", "shoes"),
])
def test_a_sort_without_a_known_direction_splits_from_the_search(
        text: str, code: str, query: str) -> None:
    """A sorting command after a search is its own clause even when its order is unknown."""
    steps = router().parse(text, code, final=True)

    assert [(step.status, step.line) for step in steps] == [
        (READY, search_line(query)), (BRAIN, None)]
