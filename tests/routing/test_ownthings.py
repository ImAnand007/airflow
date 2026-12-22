import pytest

from runtime.fast import BRAIN, READY, Router


def _parse(request: str, code: str) -> list[tuple[str, str | None]]:
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *names, **options: None, is_folder=lambda path: True)
    router.browser_path = lambda: None

    return [(step.status, step.line) for step in router.parse(request, code, final=True)]


@pytest.mark.parametrize("request_text", [
    "buscá mi pasaporte",
    "buscar mi pasaporte",
    "encontrá mi declaración de impuestos",
    "buscame mis fotos de Bariloche",
    "me podés buscar mi última factura",
    "buscá en mi Mac el presupuesto",
    "encontrá el archivo llamado presupuesto",
])
def test_what_only_the_user_has_is_never_looked_up_on_the_web_in_spanish(request_text: str) -> None:
    assert _parse(request_text, "es") == [(BRAIN, None)]


@pytest.mark.parametrize(("request_text", "address"), [
    ("buscá mi farmacia más cercana", "https://www.google.com/search?q=farmacia+m%C3%A1s+cercana"),
    ("buscá mi canción favorita en YouTube", "https://www.youtube.com/results?search_query=mi+canci%C3%B3n+favorita"),
    ("buscá mi pasaporte en la web", "https://www.google.com/search?q=pasaporte"),
    ("buscá en Google mi pasaporte", "https://www.google.com/search?q=pasaporte"),
    ("googleá mi currículum", "https://www.google.com/search?q=curr%C3%ADculum"),
])
def test_a_public_or_explicit_web_search_still_runs_in_spanish(request_text: str, address: str) -> None:
    assert _parse(request_text, "es") == [(READY, f'open_url "{address}"')]


@pytest.mark.parametrize("request_text", ["find my", "search my", "find my latest", "find email"])
def test_words_that_name_nothing_of_the_user_are_not_private(request_text: str) -> None:
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *names, **options: None)

    assert not router.pack("en").own_things.are_searched(request_text.split(), 1)
