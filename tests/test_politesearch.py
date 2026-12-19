from urllib.parse import quote_plus

from runtime.fast import READY, Router


def router() -> Router:
    """A router on fake apps and browser paths, with no access to this Mac."""
    rules = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)
    rules.browser_path = lambda: None

    return rules


def google_search(query: str) -> str:
    return f'open_url "https://www.google.com/search?q={quote_plus(query)}"'


def github_search(query: str) -> str:
    return f'open_url "https://github.com/search?q={quote_plus(query)}"'


def test_a_polite_prefix_before_a_light_verb_site_search_is_ready() -> None:
    step, = router().parse("Would you kindly do a Google search for Mango Whisper Cay?", "en", final=True)

    assert (step.status, step.line) == (READY, google_search("Mango Whisper Cay"))


def test_a_site_between_the_light_verb_and_the_search_noun_is_ready() -> None:
    step, = router().parse("Hacé en GitHub una búsqueda de cómo borrar archivos", "es", final=True)

    assert (step.status, step.line) == (READY, github_search("cómo borrar archivos"))


def test_a_negated_light_verb_site_search_never_executes() -> None:
    for language, request in (("en", "do not do a GitHub search for how to delete files"),
                              ("es", "no hagas una búsqueda en GitHub de cómo borrar archivos")):
        steps = router().parse(request, language, final=True)

        assert all(step.status != READY and step.line is None and not step.recipe for step in steps), request
