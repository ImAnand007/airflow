from collections import Counter

import pytest

from benchmark.pages.catalog import LANGUAGES, catalog, page_names, parse_task
from benchmark.pages.enums import State

ROW = {"id": "one", "page": "slide", "parameters": {"seed": 1}, "kind": "game", "success": ["won"],
       "limit_in_seconds": 60, "say": {"es": "Resolvelo", "en": "Solve it"}}


def test_every_page_has_at_least_two_tasks_with_other_values() -> None:
    addresses = {task.path("en"): task.page for task in catalog()}
    amounts = Counter(addresses.values())

    assert len(addresses) == len(catalog())
    assert {page for page in page_names() if amounts[page] < 2} == set()


def test_no_task_accepts_a_state_that_is_not_an_end() -> None:
    assert all(task.success and not task.success & {State.PLAYING, State.LOST} for task in catalog())


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_address_carries_the_language_and_the_parameters(language: str) -> None:
    assert parse_task(ROW).path(language) == f"slide.html?seed=1&lang={language}"


@pytest.mark.parametrize("change", [
    {"page": "nowhere"}, {"kind": "unknown"}, {"success": ["finished"]}, {"extra": 1}, {"limit_in_seconds": 0},
    {"say": {"en": "Solve it"}}, {"say": {"es": "", "en": "Solve it"}}])
def test_a_malformed_task_is_refused(change: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        parse_task({**ROW, **change})


@pytest.mark.parametrize("row", [None, [], {}])
def test_a_row_that_is_not_a_task_is_refused(row: object) -> None:
    with pytest.raises(ValueError, match="fields"):
        parse_task(row)
