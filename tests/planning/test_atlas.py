from __future__ import annotations

from runtime.progress.atlas import SEEN_BEFORE
from tests.support.visits import NotedPlanner, PageSession, Walk, window

REQUEST = "Rebook the Anchor Parcel pickup for the window I confirm in the parcel notes."
SECTIONS = ("Orders", "Shipments", "Schedules")
ORDERS = window(*SECTIONS, texts=["Awaiting"], rows=[("PP-1", "Tote"), ("PP-2", "Canister")])
SHIPMENTS = window(*SECTIONS, "Void label", texts=["Recent", "Anchor Parcel Ground", "Blair"],
                   rows=[("3180", "Anchor Parcel Ground"), ("3181", "Union Post"), ("8288", "Anchor Parcel Ground")])
ORDER = window("Close", texts=["Order PP-1", "Pickup window", "3:00 PM", "Gift", "Total"])


def back_and_forth(rounds: int, walk: Walk | None = None) -> Walk:
    walk = walk or Walk(REQUEST, ORDERS)
    for _ in range(rounds):
        walk.press("Shipments", SHIPMENTS).press("Orders", ORDERS)

    return walk.press("Shipments", SHIPMENTS)


def test_a_task_that_only_goes_back_is_told_the_records_close_to_its_request_that_it_never_opened() -> None:
    told = back_and_forth(3).told()

    assert SEEN_BEFORE in told
    assert told.splitlines()[-1] == ('On this screen: #8 button "3180" (Anchor Parcel Ground); '
                                     '#16 button "8288" (Anchor Parcel Ground)')


def test_a_task_that_has_its_answer_or_only_waits_is_not_pushed_to_open_more() -> None:
    assert "unless the request is already answered or only waits for something" in back_and_forth(3).told()


def test_a_record_that_was_opened_is_not_told_again() -> None:
    walk = Walk(REQUEST, SHIPMENTS).press("3180", ORDER).press("Close", SHIPMENTS).press("Orders", ORDERS)

    told = back_and_forth(3, walk).told()

    assert told.splitlines()[-1] == 'On this screen: #16 button "8288" (Anchor Parcel Ground); #12 button "3181" (Union Post)'


def test_where_nothing_is_left_to_open_the_records_of_other_screens_and_the_sections_are_told() -> None:
    walk = back_and_forth(3).press("Orders", window(*SECTIONS, texts=["Awaiting", "No results"]))
    walk.press("Shipments", SHIPMENTS).press("Orders", window(*SECTIONS, texts=["Awaiting", "No results"]))

    told = walk.told()

    assert 'On other screens: button "3180" (Anchor Parcel Ground) in button "Shipments"' in told
    assert 'Other sections: button "Schedules"' in told


def test_what_each_place_said_about_the_request_is_told() -> None:
    walk = Walk(REQUEST, ORDERS).press("PP-1", ORDER).press("Close", ORDERS)

    assert 'Already read, button "PP-1": "Pickup window" "3:00 PM"' in back_and_forth(3, walk).told()


def test_a_planner_that_sees_no_content_is_told_only_names_of_controls() -> None:
    told = back_and_forth(3).told(sees_content=False)

    assert 'button "3180"' in told
    assert "Anchor Parcel" not in told
    assert "Already read" not in told


def test_a_short_task_and_one_that_opens_new_records_are_told_nothing() -> None:
    records = Walk(REQUEST, SHIPMENTS)
    for index in range(6):
        records.press("3180", window("Close", texts=[f"Shipment {index}", "Paid"])).press("Close", SHIPMENTS)

    assert back_and_forth(1).told() == ""
    assert SEEN_BEFORE not in records.told()


def test_a_step_that_writes_starts_the_count_again() -> None:
    form = window("Orders", "Shipments", texts=["Recent"], fields=["Search"])
    walk = back_and_forth(3).press("Orders", form).act('type #3 "Anchor"', form)

    assert SEEN_BEFORE not in walk.told()


def test_what_was_told_is_not_told_again_to_a_planner_that_waits() -> None:
    walk = back_and_forth(3)

    assert SEEN_BEFORE in walk.told()
    assert SEEN_BEFORE not in walk.told()


def test_a_control_with_a_risk_is_never_told_as_something_to_open() -> None:
    risky = window(*SECTIONS, texts=["Recent"], rows=[("Delete", "Anchor Parcel Ground"), ("8288", "Anchor Parcel")])
    walk = Walk(REQUEST, ORDERS)
    for _ in range(4):
        walk.press("Shipments", risky).press("Orders", ORDERS)

    told = walk.press("Shipments", risky).told()

    assert '"8288"' in told
    assert '"Delete"' not in told


def test_a_whole_session_tells_its_planner_what_it_never_opened() -> None:
    planner = NotedPlanner(["Shipments", "Orders", "Shipments", "Orders", "Shipments", "8288"])
    session = PageSession(planner, {"Shipments": SHIPMENTS, "Orders": ORDERS, "8288": ORDER}, "Orders")

    session.handle(REQUEST, "en")

    assert SEEN_BEFORE not in planner.notes[2]
    assert '#16 button "8288" (Anchor Parcel Ground)' in planner.notes[5]
    assert session.ex.pressed[-1] == "8288"
