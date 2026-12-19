from urllib.parse import quote_plus

from runtime.fast import READY, Router


def router() -> Router:
    """A router on fake apps and browser paths, with no access to this Mac."""
    rules = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)
    rules.browser_path = lambda: None

    return rules


def github_search(query: str) -> str:
    return f'open_url "https://github.com/search?q={quote_plus(query)}"'


def test_direct_light_verb_site_searches_are_ready() -> None:
    rules = router()
    cases = (
        ("en", "Do the GitHub search for delta and estuary", "delta and estuary"),
        ("en", "Go ahead and do the GitHub search for Tiny Radar Comet", "Tiny Radar Comet"),
        ("es", "Hacé en GitHub una búsqueda de cómo borrar archivos", "cómo borrar archivos"),
    )

    for language, request, query in cases:
        step, = rules.parse(request, language, final=True)
        assert (step.status, step.line) == (READY, github_search(query)), request
