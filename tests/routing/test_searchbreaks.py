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


@pytest.mark.parametrize(("command", "language", "query", "rest"), [
    ("buscá un hotel en Roma y reservalo", "es", "hotel+en+Roma", "reservalo"),
    ("buscá zapatillas negras y compralas", "es", "zapatillas+negras", "compralas"),
    ("buscar un hotel y reservarlo", "es", "hotel", "reservarlo"),
    ("buscá un vuelo a Madrid y comprá dos pasajes", "es", "vuelo+a+Madrid", "comprá dos pasajes"),
    ("buscá un plomero y preguntale el precio", "es", "plomero", "preguntale el precio"),
    ("search for hotels in Rome and book it", "en", "hotels+in+Rome", "book it"),
    ("search for a dentist and call them", "en", "dentist", "call them"),
    ("search for a flight to Paris and buy two tickets", "en", "flight+to+Paris", "buy two tickets"),
    ("search for wireless mice and pick the cheapest", "en", "wireless+mice", "pick the cheapest"),
])
def test_an_order_told_by_its_shape_is_not_searched_for(command: str, language: str, query: str, rest: str) -> None:
    search, follow_up = _parse(command, language)

    assert (search.status, search.line) == (READY, f'open_url "{WEB}{query}"')
    assert (follow_up.status, follow_up.text) == (BRAIN, rest)


@pytest.mark.parametrize(("command", "language", "query"), [
    ("search for apps to record and share my screen", "en", "apps to record and share my screen"),
    ("search for a tool to download and save a video", "en", "tool to download and save a video"),
    ("search for ways to save money and pay the rent", "en", "ways to save money and pay the rent"),
    ("search for the best way to sell a car and buy a new one", "en", "best way to sell a car and buy a new one"),
    ("search for exercises to lose weight and build a stronger back", "en",
     "exercises to lose weight and build a stronger back"),
    ("search for where to buy and sell it", "en", "where to buy and sell it"),
    ("search for an app that can record and share my screen", "en", "app that can record and share my screen"),
    ("buscá tips para estudiar y pasar el examen", "es", "tips para estudiar y pasar el examen"),
    ("buscá requisitos para sacar el pasaporte y pagar el arancel", "es",
     "requisitos para sacar el pasaporte y pagar el arancel"),
    ("buscá la mejor forma de vender el auto y comprar uno nuevo", "es",
     "mejor forma de vender el auto y comprar uno nuevo"),
    ("buscá una app para grabar y compartir la pantalla", "es", "app para grabar y compartir la pantalla"),
    ("buscá una app que pueda grabar y compartir la pantalla", "es", "app que pueda grabar y compartir la pantalla"),
    ("buscá dónde alquilar y comprar una casa", "es", "dónde alquilar y comprar una casa"),
])
def test_what_something_is_searched_for_to_do_stays_in_the_search(command: str, language: str, query: str) -> None:
    step, = _parse(command, language)

    assert step.line == f'open_url "{WEB}{quote_plus(query)}"'


@pytest.mark.parametrize(("command", "language", "query", "rest"), [
    ("search for apps to edit photos and open the first one", "en", "apps+to+edit+photos", "first one"),
    ("search for places to eat in Rome and tell me the cheapest", "en", "places+to+eat+in+Rome", "tell me the cheapest"),
    ("buscá una app para editar fotos y abrí la primera", "es", "app+para+editar+fotos", "primera"),
])
def test_an_order_with_words_of_its_own_still_follows_such_a_search(command: str, language: str, query: str,
                                                                    rest: str) -> None:
    search, follow_up = _parse(command, language)

    assert search.line == f'open_url "{WEB}{query}"' and follow_up.text.endswith(rest)


@pytest.mark.parametrize(("command", "language", "query", "rest"), [
    ("buscá la diferencia entre un iphone 15 y un iphone 16 y compará los precios", "es",
     "diferencia entre un iphone 15 y un iphone 16", "compará los precios"),
    ("buscá las diferencias entre los dos modelos y resumilas", "es", "diferencias entre los dos modelos", "resumilas"),
    ("buscá qué necesito para hacer una torta y comprá los ingredientes", "es", "qué necesito para hacer una torta",
     "comprá los ingredientes"),
    ("buscá el mejor momento para viajar a Japón y reservá un vuelo", "es", "mejor momento para viajar a Japón",
     "reservá un vuelo"),
    ("search for the best time to visit japan and book a flight", "en", "best time to visit japan", "book a flight"),
    ("search for what documents do i need to open an account and email them to Ana", "en",
     "what documents do i need to open an account", "email them to Ana"),
    ("search for should i buy a mac mini and compare the prices", "en", "should i buy a mac mini",
     "compare the prices"),
    ("search for whether to rent or buy a house and send a summary to Ana", "en", "whether to rent or buy a house",
     "send a summary to Ana"),
])
def test_an_order_after_a_question_or_a_comparison_is_never_lost_in_the_search(command: str, language: str,
                                                                               query: str, rest: str) -> None:
    search, follow_up = _parse(command, language)

    assert search.line == f'open_url "{WEB}{quote_plus(query)}"'
    assert (follow_up.status, follow_up.text) == (BRAIN, rest)


@pytest.mark.parametrize(("command", "language", "text"), [
    ("type I love dogs and want them", "en", "I love dogs and want them"),
    ("type see you tomorrow and book it", "en", "see you tomorrow and book it"),
    ("write see you tomorrow and bring it", "en", "see you tomorrow and bring it"),
    ("escribí que vi la peli y mirarla de nuevo", "es", "que vi la peli y mirarla de nuevo"),
    ("escribí te veo mañana y reservalo", "es", "te veo mañana y reservalo"),
])
def test_what_is_dictated_is_never_cut_at_an_order(command: str, language: str, text: str) -> None:
    step, = _parse(command, language)

    assert step.status == READY and step.recipe == (f'type "{text}"',)


@pytest.mark.parametrize(("command", "language", "query"), [
    ("buscá compra y venta de autos", "es", "compra y venta de autos"),
    ("buscá vainilla y canela", "es", "vainilla y canela"),
    ("buscá mamá y papá", "es", "mamá y papá"),
    ("search for buy and hold strategy", "en", "buy and hold strategy"),
    ("search for Paul McCartney and let it be", "en", "Paul McCartney and let it be"),
    ("search for cats and why it matters", "en", "cats and why it matters"),
])
def test_words_that_only_look_like_an_order_stay_in_the_search(command: str, language: str, query: str) -> None:
    step, = _parse(command, language)

    assert step.line == f'open_url "{WEB}{quote_plus(query)}"'
