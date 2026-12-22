from __future__ import annotations

from itertools import product
from urllib.parse import quote_plus

import pytest

from runtime.fast import BRAIN, READY, Router, Step
from runtime.ownplaces import read_own_places

NAMES = ("mail", "notas", "notes", "photos", "whatsapp", "excel", "casa", "home", "teléfono", "phone", "books", "podcasts",
         "música", "music")
INSTALLED = {name: f"/Fixture/{name}.app" for name in NAMES}
WEB = "https://www.google.com/search?q="
SHOP = "https://www.amazon.com/s?k="
VIDEOS = "https://www.youtube.com/results?search_query="
ENGLISH_TOPICS = ("case", "lamp", "wallpapers", "invoice", "recipe")
ENGLISH_PLACES = ("for my phone", "for my home", "for my desktop", "for my podcasts", "for my books", "for my photos",
                  "for my mail", "for my notes", "in my home", "in my phone", "on my desktop", "in my city", "in my music")
SPANISH_TOPICS = ("virus", "ejercicios para hacer", "recetas", "factura")
SPANISH_PLACES = ("en mi casa", "en mi teléfono", "en mi zona", "en mi música", "en mis libros", "en casa",
                  "para mi teléfono", "para mis fotos", "para mi mail", "en excel")


def _parse(command: str, language: str, site: str | None = None) -> list[Step]:
    router = Router(apps_index=lambda: INSTALLED, apps_resolve=lambda *_, **__: None, is_folder=lambda _: True)
    router.browser_path = lambda: None

    return router.parse(command, language, final=True, site=site)


def _last(command: str, language: str, site: str | None = None) -> tuple[str, str | None]:
    step = _parse(command, language, site)[-1]

    return step.status, step.line


@pytest.mark.parametrize(("command", "language"), [
    ("buscá en mi mail la factura de luz", "es"),
    ("buscá en mis mails la factura de luz", "es"),
    ("buscar en mi correo facturas de luz", "es"),
    ("buscá en whatsapp a juan", "es"),
    ("buscá en notas la receta", "es"),
    ("buscame en la app de notas la receta", "es"),
    ("buscá en descargas el contrato", "es"),
    ("buscá en la carpeta documentos el contrato", "es"),
    ("buscá en google drive el presupuesto", "es"),
    ('buscá en mi mail "factura de luz"', "es"),
    ("buscá en mi mail la factura de amazon", "es"),
    ("buscá la factura de luz en mi mail", "es"),
    ("buscá facturas en mi mail", "es"),
    ("search in my mail for the invoice", "en"),
    ("search my mail for the invoice", "en"),
    ("search in notes for the recipe", "en"),
    ("search in my downloads folder for the contract", "en"),
    ("search on whatsapp for john", "en"),
    ("search in my mail for amazon", "en"),
    ("search for the invoice in my mail", "en"),
    ("search for the electricity bill in my mail", "en"),
])
def test_a_search_inside_what_the_person_keeps_never_goes_to_the_web(command: str, language: str) -> None:
    assert _last(command, language) == (BRAIN, None)


@pytest.mark.parametrize(("topic", "place"), list(product(ENGLISH_TOPICS, ENGLISH_PLACES)))
def test_an_english_topic_that_ends_in_something_of_mine_opens_results_at_once(topic: str, place: str) -> None:
    expected = quote_plus(f"{topic} {place}")

    assert _last(f"search for a {topic} {place}", "en") == (READY, f'open_url "{WEB}{expected}"')


@pytest.mark.parametrize(("topic", "place"), list(product(SPANISH_TOPICS, SPANISH_PLACES)))
def test_a_spanish_topic_that_ends_in_something_of_mine_opens_results_at_once(topic: str, place: str) -> None:
    expected = quote_plus(f"{topic} {place}")

    assert _last(f"buscá {topic} {place}", "es") == (READY, f'open_url "{WEB}{expected}"')


@pytest.mark.parametrize(("command", "language", "address"), [
    ("open amazon and search for a case for my phone", "en", SHOP + "case+for+my+phone"),
    ("open youtube and search for music for my podcasts", "en", VIDEOS + "music+for+my+podcasts"),
    ("search amazon for a case for my phone", "en", SHOP + "case+for+my+phone"),
    ("search youtube for ideas for my home", "en", VIDEOS + "ideas+for+my+home"),
    ("search youtube for the recipe in my notes", "en", VIDEOS + "the+recipe+in+my+notes"),
    ("open amazon and search for the invoice in my mail", "en", SHOP + "invoice+in+my+mail"),
    ("buscá en youtube recetas en mi casa", "es", VIDEOS + "recetas+en+mi+casa"),
    ("abrí youtube y buscá recetas en mis notas", "es", VIDEOS + "recetas+en+mis+notas"),
])
def test_a_site_that_can_be_searched_wins_over_a_place(command: str, language: str, address: str) -> None:
    assert _last(command, language) == (READY, f'open_url "{address}"')


def test_the_searchable_site_in_front_wins_over_a_place() -> None:
    line = _last("buscá recetas en mis notas", "es", "https://www.youtube.com/")

    assert line == (READY, f'open_url "{VIDEOS}recetas+en+mis+notas"')


def test_a_page_of_web_results_in_front_is_not_where_the_mail_is() -> None:
    assert _last("buscá en mi mail la factura", "es", WEB + "pan") == (BRAIN, None)


@pytest.mark.parametrize(("command", "language", "query"), [
    ("buscá cómo ordenar los mensajes en mi mail", "es", "cómo ordenar los mensajes en mi mail"),
    ("buscá filtros para usar en mis fotos", "es", "filtros para usar en mis fotos"),
    ("buscá el significado de los íconos en mi mail", "es", "significado de los íconos en mi mail"),
    ("buscá la receta de pan para anotar en mis notas", "es", "receta de pan para anotar en mis notas"),
    ("buscá en notas musicales la escala de do", "es", "en notas musicales la escala de do"),
    ("buscá en excel la fórmula para sumar", "es", "en excel la fórmula para sumar"),
    ("buscá en qué año nació Ada Lovelace", "es", "en qué año nació Ada Lovelace"),
    ('buscá "facturas en mi mail"', "es", "facturas en mi mail"),
    ("search for how to sort messages in my mail", "en", "how to sort messages in my mail"),
    ("search for filters to use in my photos", "en", "filters to use in my photos"),
    ("search for invoice templates in my documents", "en", "invoice templates in my documents"),
    ("search for whatsapp for business", "en", "whatsapp for business"),
    ("google whatsapp for business pricing", "en", "whatsapp for business pricing"),
    ("search in excel for the sum formula", "en", "in excel for the sum formula"),
])
def test_a_search_about_a_place_still_goes_to_the_web(command: str, language: str, query: str) -> None:
    assert _last(command, language) == (READY, f'open_url "{WEB}{quote_plus(query)}"')


def test_a_language_without_own_places_knows_none() -> None:
    places = read_own_places(None)

    assert places.owned_width(["mail"], 0) == 0
