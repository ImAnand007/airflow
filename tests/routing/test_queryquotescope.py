from urllib.parse import quote_plus

import pytest

from runtime.fast import BRAIN, READY, Router


def router() -> Router:
    """Build a real router on fake apps and no browser lookup."""
    rules = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)
    rules.browser_path = lambda: None

    return rules


def google_search(query: str) -> str:
    return f'open_url "https://www.google.com/search?q={quote_plus(query)}"'


def youtube_search(query: str) -> str:
    return f'open_url "https://www.youtube.com/results?search_query={quote_plus(query)}"'


@pytest.mark.parametrize(("code", "text"), [
    ("en", 'search for "bank statements" in Gmail'),
    ("en", "search for 'bank statements' in Gmail"),
    ("en", "search for “bank statements” in Gmail"),
    ("es", 'buscá "extractos bancarios" en Gmail'),
    ("es", "buscá «extractos bancarios» en Gmail"),
])
def test_quotation_around_a_query_does_not_hide_a_private_site_after_it(
        code: str, text: str) -> None:
    step, = router().parse(text, code, final=True)

    assert (step.status, step.line, step.is_private) == (BRAIN, None, True), text


@pytest.mark.parametrize(("code", "text", "query"), [
    ("en", 'search for "The Cat in the Hat" in YouTube', "The Cat in the Hat"),
    ("es", 'buscá "El gato con sombrero" en YouTube', "El gato con sombrero"),
])
def test_quotation_around_a_title_keeps_a_site_after_it_and_the_title_whole(
        code: str, text: str, query: str) -> None:
    step, = router().parse(text, code, final=True)

    assert (step.status, step.line, step.is_private) == (READY, youtube_search(query), False), text


@pytest.mark.parametrize(("code", "text", "query"), [
    ("en", 'search for "bank statements in Gmail"', "bank statements in Gmail"),
    ("es", 'buscá "extractos bancarios en Gmail"', "extractos bancarios en Gmail"),
])
def test_a_private_site_inside_a_quoted_title_stays_part_of_the_public_query(
        code: str, text: str, query: str) -> None:
    step, = router().parse(text, code, final=True)

    assert (step.status, step.line, step.is_private) == (READY, google_search(query), False), text


@pytest.mark.parametrize(("code", "text"), [
    ("en", 'play "bank statements" in Gmail'),
    ("es", 'poné un video sobre "extractos bancarios" en Gmail'),
])
def test_quotation_around_a_play_subject_does_not_hide_a_private_site_after_it(
        code: str, text: str) -> None:
    step, = router().parse(text, code, final=True)

    assert (step.status, step.line, step.is_private) == (BRAIN, None, True), text


@pytest.mark.parametrize(("code", "text", "query"), [
    ("en", 'play "bank statements in Gmail"', "bank statements in Gmail"),
    ("es", 'poné un video sobre "extractos bancarios en Gmail"', "extractos bancarios en Gmail"),
])
def test_a_private_site_inside_a_quoted_play_title_does_not_redirect_playback(
        code: str, text: str, query: str) -> None:
    step, = router().parse(text, code, final=True)

    assert (step.status, step.line, step.is_private, step.follow) == (
        READY, youtube_search(query), False, 1), text


@pytest.mark.parametrize(("text", "query"), [
    ("search for 'cats and dogs'", "cats and dogs"),
    ("search for “cats and dogs”", "cats and dogs"),
    ("search for «cats and dogs»", "cats and dogs"),
    ("buscá «gatos y perros»", "gatos y perros"),
])
def test_quotation_marks_around_a_query_are_not_sent_to_web_search(
        text: str, query: str) -> None:
    code = "es" if text.startswith("buscá") else "en"
    step, = router().parse(text, code, final=True)

    assert (step.status, step.line, step.is_private) == (READY, google_search(query), False), text


def test_an_apostrophe_inside_a_quoted_title_is_kept() -> None:
    step, = router().parse('search for "The Cat\'s Hat"', "en", final=True)

    assert (step.status, step.line) == (READY, google_search("The Cat's Hat"))
