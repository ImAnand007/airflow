from runtime.fast import BRAIN, READY, Router

FAKE_APPS = {"notes": "/fixture/Notes.app"}


def rules(code: str) -> Router:
    """A router on a fake app table, no resolver and no default browser."""
    router = Router(apps_index=lambda: dict(FAKE_APPS), apps_resolve=lambda *args, **kwargs: None)
    router.browser_path = lambda: None
    router.pack(code).folders.clear()

    return router


def steps(text: str, code: str) -> list[tuple[str, str | None]]:
    """The status and action line of each step for a final transcript."""
    parsed = rules(code).parse(text, code, final=True)

    return [(step.status, step.line) for step in parsed]


def test_opening_a_topic_named_with_an_about_phrase_searches_the_named_site() -> None:
    spanish = 'open_url "https://es.wikipedia.org/w/index.php?search=ada+lovelace"'
    english = 'open_url "https://en.wikipedia.org/w/index.php?search=ada+lovelace"'
    assert steps("abrí el artículo de Wikipedia sobre Ada Lovelace", "es") == [(READY, spanish)]
    assert steps("open the Wikipedia article about Ada Lovelace", "en") == [(READY, english)]
    assert steps("open the article about Ada Lovelace on Wikipedia", "en") == [(READY, english)]
    assert steps("abrí el artículo sobre Ada Lovelace en Wikipedia", "es") == [(READY, spanish)]


def test_opening_a_site_without_a_topic_is_still_just_the_site() -> None:
    assert steps("open Wikipedia", "en") == [(READY, 'open_url "https://www.wikipedia.org"')]
    assert steps("abrí el artículo de Wikipedia", "es") == [(BRAIN, None)]
    assert steps("abrí el artículo sobre economía", "es") == [(BRAIN, None)]
    assert steps("open the notes app", "en") == [(READY, 'open_app "Notes"')]
