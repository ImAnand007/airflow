from __future__ import annotations

import pytest

from runtime.axtree import Snapshot
from tests.support.visits import NotedPlanner, PageSession, Walk, window

REQUEST = "If Samir declines, page the engineer on call."
SECTIONS = ("Incidents", "Schedules", "Add")
LIST = window(*SECTIONS[:2], "Open", texts=["All of them"])
INCIDENT = window(*SECTIONS, texts=["Outage"])
NAMES = ("Samir", "Traffic On-Call")
REASON = "Choose someone who has already been left out."
TOLD = f'The page refused "Samir" and "Traffic On-Call" ("{REASON}"), and it will refuse them again.'


def form(*texts: str) -> Snapshot:
    return window(*NAMES, "Save", "Cancel", texts=["Add responders", *texts])


def refused(names: tuple[str, ...], reason: str = REASON) -> Walk:
    walk = Walk(REQUEST, LIST).press("Open", INCIDENT)
    for name in names:
        walk.press("Add", form()).press(name, form()).press("Save", form(reason)).press("Cancel", INCIDENT)

    return walk


def test_what_the_page_refused_is_told_with_the_sections_where_another_one_may_be() -> None:
    told = refused(NAMES).told()

    assert told.startswith(TOLD)
    assert told.endswith('in a section never opened: button "Incidents"; button "Schedules".')


def test_a_first_refusal_is_only_in_the_history() -> None:
    assert "refused" not in refused(NAMES[:1]).told()


@pytest.mark.parametrize("reason", ["Message sent", "Not available until 9:00", "Ya casi"])
def test_a_text_that_may_change_with_time_is_no_refusal(reason: str) -> None:
    assert "refused" not in refused(NAMES, reason).told()


def test_the_refusals_of_a_page_in_spanish_are_known() -> None:
    assert "refused" in refused(NAMES, "Esa persona ya fue avisada").told()


def test_opening_one_of_the_sections_ends_the_note() -> None:
    walk = refused(NAMES)
    walk.told()

    assert "refused" not in walk.press("Schedules", window(*SECTIONS, texts=["On call", "Pia"])).told()


def test_the_words_of_a_refusal_in_a_place_that_opens_are_no_refusal() -> None:
    policy = window("Close", texts=["Booked rooms", "Rooms that have already been booked"])
    walk = Walk(REQUEST, INCIDENT)
    for _ in range(3):
        walk.press("Schedules", policy).press("Close", INCIDENT)

    assert "refused" not in walk.told()


def test_a_whole_session_tells_its_planner_what_was_refused() -> None:
    planner = NotedPlanner(["Samir", "Save", "Cancel", "Traffic On-Call", "Save", "Cancel"])
    pages = {"Samir": form(), "Save": form(REASON), "Cancel": form(), "Traffic On-Call": form()}
    session = PageSession(planner, pages, "Cancel")

    session.handle(REQUEST, "en")

    assert [TOLD in notes for notes in planner.notes[:6]] == [False] * 5 + [True]
