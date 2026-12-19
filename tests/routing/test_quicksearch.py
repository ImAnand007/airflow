from urllib.parse import quote_plus

from runtime.fast import BRAIN, READY, Router


def router() -> Router:
    """A router on fake apps and browser paths, with no access to this Mac."""
    rules = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)
    rules.browser_path = lambda: None

    return rules


def search_line(base: str, query: str) -> str:
    return f'open_url "{base}{quote_plus(query)}"'


def youtube(query: str) -> str:
    return search_line("https://www.youtube.com/results?search_query=", query)


def test_site_search_accepts_polite_requests_and_subject_wrappers() -> None:
    rules = router()
    cases = (
        ("es", "Me gustaría que busques en Google cómics sobre bosques y ríos",
         "https://www.google.com/search?q=", "bosques y ríos"),
        ("en", "Could you please search GitHub for a game about river forts",
         "https://github.com/search?q=", "river forts"),
        ("es", "Necesito que hagas una búsqueda en Wikipedia sobre glaciares y volcanes",
         "https://es.wikipedia.org/w/index.php?search=", "glaciares y volcanes"),
        ("en", "Do a search on Google about tides and currents",
         "https://www.google.com/search?q=", "tides and currents"),
        ("en", "Do the GitHub search for delta and estuary",
         "https://github.com/search?q=", "delta and estuary"),
        ("es", "Hacéme la búsqueda en Wikipedia de selvas y desiertos",
         "https://es.wikipedia.org/w/index.php?search=", "selvas y desiertos"),
        ("es", "Buscar en Wikipedia sobre ríos y montañas",
         "https://es.wikipedia.org/w/index.php?search=", "ríos y montañas"),
        ("es", "Podría buscar en Google recetas y consejos",
         "https://www.google.com/search?q=", "recetas y consejos"),
        ("en", "Search Google Books for The Hidden Garden",
         "https://www.google.com/search?q=", "The Hidden Garden"),
    )

    for language, request, base, query in cases:
        step, = rules.parse(request, language, final=True)
        assert (step.status, step.line) == (READY, search_line(base, query)), request


def test_site_first_search_keeps_the_subject_and_conjunction() -> None:
    rules = router()
    cases = (
        ("es", "En YouTube, buscá recetas de pan y fermentación", "recetas de pan y fermentación"),
        ("en", "On YouTube, search for a video about baking bread and fermenting dough",
         "baking bread and fermenting dough"),
        ("es", "YouTube buscá guitarra clásica y flamenco", "guitarra clásica y flamenco"),
    )

    for language, request, query in cases:
        step, = rules.parse(request, language, final=True)
        assert (step.status, step.line) == (READY, youtube(query)), request


def test_bare_search_preserves_conjunctions_even_when_a_verb_follows() -> None:
    rules = router()
    cases = (
        ("en", "search for how to cut and paste text", "how to cut and paste text"),
        ("es", "buscá cómo revisar y editar el borrador", "cómo revisar y editar el borrador"),
        ("en", "search for black and white photos", "black and white photos"),
        ("es", "buscá un video sobre fotografía en blanco y negro", "fotografía en blanco y negro"),
    )

    for language, request, query in cases:
        step, = rules.parse(request, language, final=True)
        if "video" in request:
            expected = youtube(query)
        else:
            expected = search_line("https://www.google.com/search?q=", query)
        assert (step.status, step.line) == (READY, expected), request


def test_courtesy_words_do_not_leak_into_the_query() -> None:
    rules = router()
    cases = (
        ("es", "Buscar en Google Silent Orchard Study, por favor",
         "https://www.google.com/search?q=", "Silent Orchard Study"),
        ("en", "Could you search Google for comet tail composition for me?",
         "https://www.google.com/search?q=", "comet tail composition"),
        ("en", "Go ahead and do the GitHub search for Tiny Radar Comet",
         "https://github.com/search?q=", "Tiny Radar Comet"),
        ("es", "Hacéme el favor y buscá en Google Cobalt Letters",
         "https://www.google.com/search?q=", "Cobalt Letters"),
    )

    for language, request, base, query in cases:
        step, = rules.parse(request, language, final=True)
        assert (step.status, step.line) == (READY, search_line(base, query)), request


def test_search_negative_matches_do_not_hijack_or_fire() -> None:
    rules = router()

    opened, = rules.parse("abrí GitHub", "es", final=True)
    assert (opened.status, opened.line) == (READY, 'open_url "https://github.com"')

    words, = rules.parse("buscá hoteles y vuelos", "es", final=True)
    expected = search_line("https://www.google.com/search?q=", "hoteles y vuelos")
    assert (words.status, words.line) == (READY, expected)

    maps, = rules.parse("buscá un video sobre mapas antiguos", "es", final=True)
    expected = search_line("https://www.youtube.com/results?search_query=", "mapas antiguos")
    assert (maps.status, maps.line) == (READY, expected)

    kayak, = rules.parse("buscá un video sobre cómo remar en kayak de mar", "es", final=True)
    expected = search_line("https://www.youtube.com/results?search_query=", "cómo remar en kayak de mar")
    assert (kayak.status, kayak.line) == (READY, expected)

    for language, request in (("es", "en YouTube buscá"), ("en", "search for"),
                              ("en", "the book is on the table")):
        step, = rules.parse(request, language, final=True)
        assert (step.status, step.line) == (BRAIN, None), request


def test_conjunction_before_a_word_near_a_verb_stays_in_the_query() -> None:
    rules = router()
    cases = (
        ("es", "buscá flamenco y danza", search_line("https://www.google.com/search?q=", "flamenco y danza")),
        ("es", "buscá en YouTube flamenco y danza", youtube("flamenco y danza")),
        ("es", "En YouTube, buscá flamenco y danza", youtube("flamenco y danza")),
        ("es", "buscá un video sobre flamenco y danza", youtube("flamenco y danza")),
        ("es", "poné un video sobre flamenco y danza", youtube("flamenco y danza")),
    )

    for language, request, expected in cases:
        step, = rules.parse(request, language, final=True)
        assert (step.status, step.line) == (READY, expected), request


def test_search_conjunctions_keep_actual_command_boundaries() -> None:
    rules = router()

    steps = rules.parse("buscá Spinetta y poné el primero", "es", final=True)
    assert [(step.status, step.line) for step in steps] == [
        (READY, search_line("https://www.google.com/search?q=", "Spinetta")), (BRAIN, None)]

    steps = rules.parse("buscá hoteles y abrí GitHub", "es", final=True)
    assert [(step.status, step.line) for step in steps] == [
        (READY, search_line("https://www.google.com/search?q=", "hoteles")),
        (READY, 'open_url "https://github.com"')]

    steps = rules.parse("buscá en YouTube flamenco y abrí GitHub", "es", final=True)
    assert [(step.status, step.line) for step in steps] == [
        (READY, youtube("flamenco")), (READY, 'open_url "https://github.com"')]

    steps = rules.parse("search for cats and search for dogs", "en", final=True)
    assert [(step.status, step.line) for step in steps] == [
        (READY, search_line("https://www.google.com/search?q=", "cats")),
        (READY, search_line("https://www.google.com/search?q=", "dogs"))]


def test_local_site_and_bare_searches_preserve_conjunctions() -> None:
    rules = router()

    step, = rules.parse("buscá licuadora y procesadora", "es", final=True,
                        site="https://www.mercadolibre.com.ar/")
    expected = 'open_url "https://listado.mercadolibre.com.ar/licuadora-y-procesadora"'
    assert (step.status, step.line) == (READY, expected)

    steps = rules.parse("abrí YouTube y buscá flamenco y danza", "es", final=True)
    assert [(step.status, step.line) for step in steps] == [
        (READY, 'open_url "https://www.youtube.com"'), (READY, youtube("flamenco y danza"))]
