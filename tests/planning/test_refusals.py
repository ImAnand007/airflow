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
    assert "one shown here that it did not refuse" in told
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


def test_another_choice_that_passes_ends_the_note() -> None:
    def times(*texts: str) -> Snapshot:
        rows = [("10:00", "Blue room"), ("10:30", "Red room"), ("11:00", "Attic")]

        return window(*SECTIONS[:2], "Book", texts=["Pick a time", *texts], rows=rows)

    walk = Walk("Book the first free time", LIST).press("Open", times())
    for name in ("10:00", "10:30"):
        walk.press(name, times()).press("Book", times("That time is already booked"))
    told = walk.told()
    walk.press("11:00", times()).press("Book", window(*SECTIONS, texts=["Confirmed"]))

    assert 'refused "10:00" and "10:30"' in told
    assert "refused" not in walk.told()


def test_what_is_refused_at_once_is_told_by_its_own_name() -> None:
    walk = Walk(REQUEST, LIST).press("Open", form())
    for name in NAMES:
        walk.press(name, form(*(f"{other} has already been paged" for other in NAMES[:NAMES.index(name) + 1])))

    assert walk.told().startswith('The page refused "Samir" and "Traffic On-Call"')


@pytest.mark.parametrize("reason", ["That username is already taken", "Ese usuario ya está en uso"])
def test_a_written_text_that_is_refused_is_no_control_to_leave_alone(reason: str) -> None:
    def join(*texts: str) -> Snapshot:
        return window("Sign up", *SECTIONS[:2], texts=["Create account", *texts], fields=["Username"])

    walk = Walk("Sign up with a free username", LIST).press("Open", join())
    for name in ("pia", "pia2", "pia3"):
        walk.act("press #4", walk.shown).act(f'type #4 "{name}"', join()).press("Sign up", join(reason))

    assert "refused" not in walk.told()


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
