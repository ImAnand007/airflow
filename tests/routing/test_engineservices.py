from __future__ import annotations

import pytest

from runtime.fast import BRAIN, READY, Router

REQUESTS = (("es", "buscá vuelos de Buenos Aires a Madrid"), ("en", "search for flights to Madrid"))


@pytest.mark.parametrize(("language", "request_text"), REQUESTS)
@pytest.mark.parametrize("page", ["https://www.google.com/travel/flights", "https://www.google.com/maps/@-34.6,-58.4"])
def test_a_search_said_over_another_service_of_the_engine_is_planned_there(
        page: str, language: str, request_text: str) -> None:
    [step] = Router().parse(request_text, language, final=True, site=page)

    assert (step.status, step.line) == (BRAIN, None)


@pytest.mark.parametrize(("language", "request_text"), REQUESTS)
@pytest.mark.parametrize("page", ["https://www.google.com", "https://www.google.com/", "https://www.google.com/search?q=a"])
def test_a_search_said_over_the_engine_itself_opens_its_results(page: str, language: str, request_text: str) -> None:
    [step] = Router().parse(request_text, language, final=True, site=page)

    assert step.status == READY
    assert step.line.startswith('open_url "https://www.google.com/search?q=')


def test_the_engine_named_over_one_of_its_services_opens_its_results() -> None:
    [step] = Router().parse("buscá en google el clima", "es", final=True, site="https://www.google.com/travel/flights")

    assert step.status == READY


@pytest.mark.parametrize(("language", "request_text"), [
    ("es", "googleá el clima en Madrid"),
    ("es", "buscá en internet el clima en Madrid"),
    ("en", "google the weather in Madrid"),
    ("en", "search the web for the weather in Madrid"),
])
@pytest.mark.parametrize("page", ["https://www.google.com/travel/flights", "https://www.google.com/maps/@-34.6,-58.4"])
def test_the_web_asked_for_over_a_service_of_the_engine_opens_its_results(
        page: str, language: str, request_text: str) -> None:
    [step] = Router().parse(request_text, language, final=True, site=page)

    assert step.status == READY
    assert step.line.startswith('open_url "https://www.google.com/search?q=')
