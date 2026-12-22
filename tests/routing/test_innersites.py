from __future__ import annotations

import pytest

from runtime.fast import BRAIN, READY, Router, Step


def _parse(command: str, language: str) -> list[Step]:
    router = Router(apps_index=dict, apps_resolve=lambda *_, **__: None, is_folder=lambda _: False)
    router.browser_path = lambda: None

    return router.parse(command, language, final=True)


@pytest.mark.parametrize(("command", "language", "address"), [
    ("abrí google maps y buscá una farmacia", "es", "https://www.google.com/maps/search/farmacia"),
    ("open google maps and search for a pharmacy", "en", "https://www.google.com/maps/search/pharmacy"),
    ("buscá farmacias en google maps", "es", "https://www.google.com/maps/search/farmacias"),
    ("buscá imágenes de gatos", "es", "https://www.google.com/search?tbm=isch&q=gatos"),
    ("buscá noticias sobre energía solar", "es", "https://news.google.com/search?q=energ%C3%ADa+solar"),
    ("abrí youtube music y buscá tango", "es", "https://music.youtube.com/search?q=tango"),
])
def test_a_site_inside_another_one_is_searched_by_its_own_address(command: str, language: str, address: str) -> None:
    step = _parse(command, language)[-1]

    assert (step.status, step.line) == (READY, f'open_url "{address}"')


@pytest.mark.parametrize(("command", "language"), [
    ("abrí gmail y buscá el mail del banco", "es"),
    ("open gmail and search for the bank statement", "en"),
    ("abrí google drive y buscá el presupuesto", "es"),
    ("abrí google calendar y buscá la reunión con ana", "es"),
])
def test_what_a_private_site_keeps_is_never_searched_on_the_web(command: str, language: str) -> None:
    opening, search = _parse(command, language)

    assert opening.status == READY
    assert (search.status, search.line) == (BRAIN, None)
