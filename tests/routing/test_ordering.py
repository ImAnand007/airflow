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


def test_an_ordering_word_opening_a_clause_does_not_hide_its_verb() -> None:
    both = [(READY, 'open_url "https://www.wikipedia.org"'), (READY, 'open_url "https://example.com"')]
    assert steps("first open Wikipedia and then open example.com", "en") == both
    assert steps("primero abrí Wikipedia y después abrí example.com", "es") == both
    # the ordering word may also close the first clause
    assert steps("open Wikipedia first and then open example.com", "en") == both
    assert steps("abrí Wikipedia primero y después abrí example.com", "es") == both


def test_an_ordinal_after_a_verb_is_still_the_nth_result_of_the_page() -> None:
    for text, code, ordinal in (("poné el primero", "es", 1), ("entrá a la primera", "es", 1),
                                ("play the first one", "en", 1)):
        (step,) = rules(code).parse(text, code, final=True)

        assert (step.status, step.ordinal) == (BRAIN, ordinal), text
