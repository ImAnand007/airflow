from __future__ import annotations

from urllib.parse import quote_plus

import pytest

from runtime.fast import BRAIN, READY, Router, Step

WEB = "https://www.google.com/search?q="
VIDEOS = "https://www.youtube.com/results?search_query="
SHOP = "https://listado.mercadolibre.com.ar/"


def _router() -> Router:
    router = Router(apps_index=dict, apps_resolve=lambda *_, **__: None, is_folder=lambda _: False)
    router.browser_path = lambda: None

    return router


def _parse(command: str, language: str) -> list[Step]:
    return _router().parse(command, language, final=True)


@pytest.mark.parametrize(("command", "language", "address", "rest"), [
    ("buscá el clima en Rosario y decime si llueve", "es", WEB + "clima+en+Rosario", "decime si llueve"),
    ("buscá una receta de pan y resumila", "es", WEB + "receta+de+pan", "resumila"),
    ("buscá un vuelo a Salta y mandáselo a Ana", "es", WEB + "vuelo+a+Salta", "mandáselo a Ana"),
    ("buscá una licuadora en Mercado Libre y agregala al carrito", "es", SHOP + "licuadora", "agregala al carrito"),
    ("buscá un video de perros y ponelo", "es", VIDEOS + "perros", "ponelo"),
    ("search for the weather in Rosario and tell me if it rains", "en", WEB + "weather+in+Rosario",
     "tell me if it rains"),
    ("search for a bread recipe and summarize it", "en", WEB + "bread+recipe", "summarize it"),
])
def test_what_is_asked_of_the_results_is_not_searched_for(command: str, language: str, address: str,
                                                          rest: str) -> None:
    search, follow_up = _parse(command, language)

    assert (search.status, search.line) == (READY, f'open_url "{address}"')
    assert (follow_up.status, follow_up.text) == (BRAIN, rest)


def test_a_search_that_asks_for_what_it_found_is_one_task() -> None:
    command = "buscá el clima en Rosario y decime si llueve"

    assert _router().is_task(_parse(command, "es"), command, "es")


def test_results_named_by_a_pronoun_are_ordered_by_their_address() -> None:
    steps = _parse("buscá una licuadora en Mercado Libre y ordenalas por menor precio", "es")

    assert [step.line for step in steps] == [
        f'open_url "{SHOP}licuadora"', f'open_url "{SHOP}licuadora_OrderId_PRICE_NoIndex_True"']


@pytest.mark.parametrize(("command", "query"), [
    ("buscá crear y editar videos", "crear y editar videos"),
    ("buscá copiar y pegar en mac", "copiar y pegar en mac"),
    ("buscá cómo copiar un texto y mandalo por mail", "cómo copiar un texto y mandalo por mail"),
    ("buscá yoga y mandala", "yoga y mandala"),
])
def test_two_things_searched_for_stay_together(command: str, query: str) -> None:
    step, = _parse(command, "es")

    assert step.line == f'open_url "{WEB}{quote_plus(query)}"'
