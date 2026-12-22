from __future__ import annotations

import pytest

from runtime.progress.unfilled import LEFT_UNFILLED
from tests.support.visits import NotedPlanner, PageSession, Walk, window

REQUEST = "Page the engineer on call about the outage."
INCIDENT = window("Notify", "Timeline", texts=["Outage", "Declined"])
FORM = window("Send", "Cancel", texts=["Notify responder"], fields=["message"])
TOLD = LEFT_UNFILLED.format(count=2)


def opened_and_left(times: int) -> Walk:
    walk = Walk(REQUEST, INCIDENT)
    for _ in range(times):
        walk.press("Notify", FORM).press("Cancel", INCIDENT)

    return walk.press("Notify", FORM)


def test_a_form_opened_again_and_never_filled_in_is_told_to_be_filled_in() -> None:
    assert opened_and_left(2).told() == TOLD


def test_a_form_left_once_is_not_told() -> None:
    assert opened_and_left(1).told() == ""


def test_the_page_that_opens_the_form_is_told_nothing_of_it() -> None:
    assert "nothing done in it" not in opened_and_left(2).press("Cancel", INCIDENT).told()


def test_a_form_that_was_written_in_is_not_told() -> None:
    walk = Walk(REQUEST, INCIDENT).press("Notify", FORM).act('type #3 "Please help"', FORM).press("Cancel", INCIDENT)
    walk.press("Notify", FORM).press("Cancel", INCIDENT).press("Notify", FORM)

    assert "nothing done in it" not in walk.told()


@pytest.mark.parametrize("other", [
    window("Send", "Cancel", texts=["Notify responder"]),
    window(*(f"Section {index}" for index in range(20)), "Send", "Cancel", fields=["Search"]),
])
def test_only_a_small_window_with_an_empty_field_is_a_form(other) -> None:
    walk = Walk(REQUEST, INCIDENT)
    for _ in range(3):
        walk.press("Notify", other).press("Cancel", INCIDENT)

    assert "nothing done in it" not in walk.press("Notify", other).told()


def test_a_whole_session_tells_its_planner_of_the_form_it_leaves_unfilled() -> None:
    planner = NotedPlanner(["Notify", "Cancel", "Notify", "Cancel", "Notify", "Send"])
    session = PageSession(planner, {"Notify": FORM, "Cancel": INCIDENT}, "Cancel")

    session.handle(REQUEST, "en")

    assert [TOLD in notes for notes in planner.notes[:6]] == [False] * 5 + [True]


def test_a_form_that_is_sent_with_its_optional_field_empty_is_not_told() -> None:
    walk = Walk("Add three things", window("Add", texts=["Cart: 0"]))
    for count in range(1, 3):
        walk.press("Add", FORM).press("Send", window("Add", texts=[f"Cart: {count}"]))

    assert walk.press("Add", FORM).told() == ""


def test_a_short_list_with_a_search_field_whose_records_are_opened_one_by_one_is_not_told() -> None:
    contacts = window("Ana", "Beto", "Carla", texts=["Contactos"], fields=["Buscar"])
    walk = Walk("Abrí cada contacto y leé su teléfono", contacts)
    for name in ("Ana", "Beto"):
        walk.press(name, window("Volver", texts=[name, "Teléfono"])).press("Volver", contacts)

    assert walk.told() == ""
