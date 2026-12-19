from urllib.parse import quote_plus

import pytest

from runtime.fast import BRAIN, READY, Router


def router() -> Router:
    rules = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)
    rules.browser_path = lambda: None

    return rules


def google_search(query: str) -> str:
    return f'open_url "https://www.google.com/search?q={quote_plus(query)}"'


def youtube_search(query: str) -> str:
    return f'open_url "https://www.youtube.com/results?search_query={quote_plus(query)}"'


@pytest.mark.parametrize(("code", "text"), [
    ("en", "search for bank statements in Gmail"),
    ("en", "search in Gmail for bank statements"),
    ("en", "search Gmail for bank statements"),
    ("en", "look for bank statements in Gmail"),
    ("en", "find bank statements in Gmail"),
    ("en", "search for bank statements in my Gmail"),
    ("en", "search for my balance in Galicia"),
    ("en", 'search for "bank statements" in Gmail'),
    ("es", "buscá extractos bancarios en Gmail"),
    ("es", "buscá en Gmail extractos bancarios"),
    ("es", "buscá extractos bancarios en mi Gmail"),
    ("es", "buscá mi saldo en Galicia"),
])
def test_explicit_private_searches_fail_closed_in_both_languages(code: str, text: str) -> None:
    step, = router().parse(text, code, final=True)

    assert (step.status, step.line, step.is_private) == (BRAIN, None, True), text


@pytest.mark.parametrize(("code", "text"), [
    ("en", "play bank statements in Gmail"),
    ("es", "poné un video sobre extractos bancarios en Gmail"),
])
def test_explicit_private_playback_searches_fail_closed_in_both_languages(code: str, text: str) -> None:
    step, = router().parse(text, code, final=True)

    assert (step.status, step.line, step.is_private) == (BRAIN, None, True), text


@pytest.mark.parametrize(("code", "text"), [
    ("en", "What makes thunder, look it up in Gmail"),
    ("en", "What makes thunder, look it up on Gmail"),
    ("en", "search for bank statements, look it up in Gmail"),
    ("es", "Qué hace el trueno, buscalo en Gmail"),
])
def test_trailing_searches_on_private_sites_fail_closed_and_stay_private(code: str, text: str) -> None:
    step, = router().parse(text, code, final=True)

    assert (step.status, step.line, step.is_private) == (BRAIN, None, True), text


def test_a_trailing_search_never_hides_a_private_site_named_in_the_query() -> None:
    step, = router().parse("search for bank statements on Gmail, look it up on YouTube", "en", final=True)

    assert (step.status, step.line, step.is_private) == (BRAIN, None, True)


def test_a_quoted_title_keeps_site_words_and_a_private_destination_outside_it_still_fails_closed() -> None:
    public, = router().parse('search for "The Cat in the Hat" in YouTube', "en", final=True)
    assert (public.status, public.line, public.is_private) == (READY, youtube_search("The Cat in the Hat"), False)

    quoted, = router().parse('search for "bank statements in Gmail"', "en", final=True)
    assert (quoted.status, quoted.line, quoted.is_private) == (
        READY, google_search("bank statements in Gmail"), False)


@pytest.mark.parametrize(("text", "line"), [
    ("search for Spinetta in YouTube", youtube_search("Spinetta")),
    ("search for Spinetta on YouTube", youtube_search("Spinetta")),
    ("search for Google on YouTube", youtube_search("Google")),
    ("search for flights in Bariloche", google_search("flights in Bariloche")),
    ("search for flights to Bariloche", google_search("flights to Bariloche")),
    ("search for Google in English", google_search("Google in English")),
])
def test_public_searches_keep_their_public_subject_and_destination(text: str, line: str) -> None:
    step, = router().parse(text, "en", final=True)

    assert (step.status, step.line, step.is_private) == (READY, line, False), text


def test_a_public_page_in_front_keeps_searching_there_without_becoming_private() -> None:
    step, = router().parse("search for flights to Bariloche", "en", final=True, site="https://www.youtube.com/")

    assert (step.status, step.line, step.is_private) == (
        READY, youtube_search("flights to Bariloche"), False)


def test_a_public_trailing_search_still_works() -> None:
    step, = router().parse("What makes thunder, look it up on YouTube", "en", final=True)

    assert (step.status, step.line, step.is_private) == (
        READY, youtube_search("What makes thunder"), False)
