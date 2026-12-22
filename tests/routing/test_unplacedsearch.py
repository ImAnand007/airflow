from __future__ import annotations

import pytest

from runtime.fast import READY, Router, Step
from runtime.frontsearch import has_own_search
from runtime.snapshot import Element, Snapshot

SHOP = "https://www.amazon.com/"
BROWSER = "/Fixture/Google Chrome.app"
INSTALLED = {"google chrome": BROWSER}
APP = {"bundle_id": "com.example.maps", "name": "Maps"}


def _parse(command: str, language: str, site: str | None = None) -> list[Step]:
    router = Router(apps_index=lambda: INSTALLED, apps_resolve=lambda *_, **__: None, is_folder=lambda _: True)
    router.browser_path = lambda: BROWSER

    return router.parse(command, language, final=True, site=site)


def _field(**changes: object) -> Element:
    described: dict = {"id": 1, "role": "AXTextField", "kind": "searchfield", "label": "Buscar"} | changes

    return Element(**described)


@pytest.mark.parametrize(("command", "language"), [
    ("buscá el Obelisco de Buenos Aires", "es"),
    ("buscar la tipografía Futura", "es"),
    ("buscame el clima", "es"),
    ("search for pizza near me", "en"),
    ("look for the Eiffel Tower", "en"),
])
def test_a_search_that_names_no_place_is_told_apart(command: str, language: str) -> None:
    step = _parse(command, language)[-1]

    assert (step.status, step.is_unplaced) == (READY, True)


@pytest.mark.parametrize(("command", "language"), [
    ("buscá en la web el Obelisco", "es"),
    ("buscá el Obelisco en internet", "es"),
    ("buscá el Obelisco en google", "es"),
    ("buscá en google el Obelisco", "es"),
    ("googleá el Obelisco", "es"),
    ("buscá el Obelisco en wikipedia", "es"),
    ("abrí google chrome y buscá el Obelisco", "es"),
    ("search the web for pizza near me", "en"),
    ("search for pizza near me on google", "en"),
    ("google pizza near me", "en"),
    ("search youtube for pizza recipes", "en"),
    ("buscá farmacias en google maps", "es"),
    ("buscá en google maps la calle Florida", "es"),
    ("search google maps for pizza", "en"),
    ("search google images for cats", "en"),
    ("open amazon and search for a lamp", "en"),
    ("open google chrome and search for pizza", "en"),
])
def test_a_search_that_names_the_web_or_a_site_opens_at_once(command: str, language: str) -> None:
    step = _parse(command, language)[-1]

    assert (step.status, step.is_unplaced) == (READY, False)
    assert (step.line or "").startswith("open_url ")


def test_a_search_with_a_page_open_belongs_to_that_page() -> None:
    step = _parse("buscá una lámpara", "es", site=SHOP)[-1]

    assert (step.status, step.is_unplaced) == (READY, False)


@pytest.mark.parametrize("field", [
    _field(),
    _field(kind="textfield", role="AXSearchField"),
    _field(kind="textfield", subrole="AXSearchField"),
    _field(kind="textfield", region="search"),
])
def test_an_app_that_shows_a_search_field_can_search(field: Element) -> None:
    assert has_own_search(Snapshot(app=APP, elements=[field]))


@pytest.mark.parametrize("field", [
    _field(enabled=False),
    _field(offscreen=True),
    _field(secure=True),
    _field(kind="textfield"),
    _field(kind="button", role="AXButton", region="search"),
])
def test_a_field_that_cannot_take_a_search_is_not_one(field: Element) -> None:
    assert not has_own_search(Snapshot(app=APP, elements=[field]))


def test_a_browser_keeps_its_own_way_to_search() -> None:
    browser = {"bundle_id": "com.google.Chrome", "name": "Google Chrome"}

    assert not has_own_search(Snapshot(app=browser, elements=[_field()]))


def test_the_search_of_a_page_under_an_address_field_is_not_one_of_an_app() -> None:
    address = _field(id=2, kind="textfield", label="Address")

    assert not has_own_search(Snapshot(app=APP, elements=[address, _field(in_web=True)]))


def test_an_app_drawn_as_a_page_can_search() -> None:
    message = _field(id=2, kind="textfield", label="Message", in_web=True)

    assert has_own_search(Snapshot(app=APP, elements=[_field(in_web=True), message]))


def test_an_app_that_searches_and_shows_a_page_can_search() -> None:
    assert has_own_search(Snapshot(app=APP, elements=[_field(), _field(id=2, in_web=True)]))


def test_a_window_with_nothing_in_it_has_no_search() -> None:
    assert not has_own_search(Snapshot(app={}))
