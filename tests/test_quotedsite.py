from urllib.parse import quote_plus

import pytest

from runtime.fast import BRAIN, READY, Router


def router() -> Router:
    """Build a real router on fake apps and no browser lookup."""
    rules = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)
    rules.browser_path = lambda: None

    return rules


@pytest.mark.parametrize(("text", "code"), [
    ('translate "open Safari"', "en"),
    ("translate open Safari", "en"),
    ('traducí "abrí Safari"', "es"),
])
def test_a_translation_request_never_launches_the_quoted_command(text: str, code: str) -> None:
    """Translating a command keeps it as content and leaves the request to the planner."""
    steps = router().parse(text, code, final=True)

    assert steps
    assert all(step.status != READY and step.line is None for step in steps), text
    assert not any(step.control for step in steps), text


@pytest.mark.parametrize(("text", "code"), [
    ('translate "hello"', "en"),
    ('traducí "hola"', "es"),
])
def test_a_plain_translation_is_not_routed_as_a_site_action(text: str, code: str) -> None:
    """A translation request at the start is a question verb, not the Translate site."""
    step, = router().parse(text, code, final=True)

    assert (step.status, step.line) == (BRAIN, None)


@pytest.mark.parametrize(("text", "code", "query"), [
    ("En YouTube, buscá guitarra clásica", "es", "guitarra clásica"),
    ("On YouTube search for classical guitar", "en", "classical guitar"),
    ("YouTube buscá guitarra clásica", "es", "guitarra clásica"),
])
def test_site_leading_searches_still_open_the_site_search(text: str, code: str, query: str) -> None:
    """A site named before its search verb keeps its own search page."""
    step, = router().parse(text, code, final=True)

    expected = f'open_url "https://www.youtube.com/results?search_query={quote_plus(query)}"'
    assert (step.status, step.line) == (READY, expected)


def test_a_search_verb_that_names_a_site_keeps_its_quoted_query() -> None:
    """Google as a verb searches for the quoted command instead of launching it."""
    step, = router().parse('google "open Safari"', "en", final=True)

    expected = f'open_url "https://www.google.com/search?q={quote_plus("open Safari")}"'
    assert (step.status, step.line) == (READY, expected)
