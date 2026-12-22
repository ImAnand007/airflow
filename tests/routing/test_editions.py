import pytest

from runtime.fast import READY, Router
from training import html_screens


def _router() -> Router:
    rules = Router(apps_index=lambda: {}, apps_resolve=lambda *names, **options: None, is_folder=lambda path: False)
    rules.browser_path = lambda: None

    return rules


def _lines(request: str, language: str, site: str | None = None) -> list[tuple[str, str | None]]:
    return [(step.status, step.line) for step in _router().parse(request, language, final=True, site=site)]


@pytest.mark.parametrize(("request_text", "language", "address"), [
    ("search Wikipedia for Ada Lovelace", "en", "https://en.wikipedia.org/w/index.php?search=Ada+Lovelace"),
    ("look up Ada Lovelace on Wikipedia", "en", "https://en.wikipedia.org/w/index.php?search=Ada+Lovelace"),
    ("who was Ada Lovelace, look it up on Wikipedia", "en",
     "https://en.wikipedia.org/w/index.php?search=who+was+Ada+Lovelace"),
    ("buscá Ada Lovelace en Wikipedia", "es", "https://es.wikipedia.org/w/index.php?search=Ada+Lovelace"),
    ("buscá en Wikipedia Ada Lovelace", "en", "https://es.wikipedia.org/w/index.php?search=Ada+Lovelace"),
])
def test_a_site_with_editions_is_searched_in_the_language_of_the_request(
        request_text: str, language: str, address: str) -> None:
    assert _lines(request_text, language) == [(READY, f'open_url "{address}"')]


def test_the_site_in_front_is_searched_in_the_language_of_the_request() -> None:
    assert _lines("search for Ada", "en", "https://www.wikipedia.org") == [
        (READY, 'open_url "https://en.wikipedia.org/w/index.php?search=Ada"')]
    assert _lines("buscá Ada", "es", "https://www.wikipedia.org") == [
        (READY, 'open_url "https://es.wikipedia.org/w/index.php?search=Ada"')]


def test_a_site_with_one_edition_is_searched_the_same_way_in_every_language() -> None:
    address = 'open_url "https://github.com/search?q=whisper"'

    assert _lines("search GitHub for whisper", "en") == [(READY, address)]
    assert _lines("buscá whisper en GitHub", "es") == [(READY, address)]


def test_a_results_page_of_the_catalogue_names_one_edition() -> None:
    address = html_screens.search_url("https://{language}.example.org/?q={q}", "plus", "two words")

    assert address == "https://en.example.org/?q=two+words"
