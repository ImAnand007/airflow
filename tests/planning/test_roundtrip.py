from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.afterthought import is_called_for
from runtime.axtree import Element, Snapshot
from runtime.progress.roundtrip import GOING_ROUND
from runtime.progress.tracker import STUCK, Progress
from runtime.session_types import Report

TOLD = GOING_ROUND.partition("{")[0]
WAITED = "wait   -> waited 1 time(s): nothing new yet"
ORDERS, SHIPMENTS = 'press #1 (button "Orders")', 'press #2 (button "Shipments")'
CLOSE = 'press #1 (button "Close")'
PRESS = 'press #1 (button "Go")'
Step = tuple[str, Snapshot]
Screen = Callable[[int], Snapshot]


def page(*names: str, texts: Sequence[str] = ()) -> Snapshot:
    elements = [Element(index, "AXButton", "button", name, handle=name) for index, name in enumerate(names, start=1)]

    return Snapshot({"pid": 1}, elements=elements, texts=list(texts))


def orders(seconds: int, age: int = 1) -> Snapshot:
    return page("Orders", "Shipments", f"Note, {age} min", texts=["Awaiting", f"1:56:{seconds:02} AM", f"{age} min"])


def shipments(seconds: int, _: int = 1) -> Snapshot:
    return page("Orders", "Shipments", "Carrier Pickups", texts=["Shipped", f"1:56:{seconds:02} AM"])


def follow(steps: Sequence[Step], first: Snapshot) -> Progress:
    progress = Progress(Report("en", ""), [], None)
    progress.observe(first)
    for line, after in steps:
        if line == WAITED:
            progress.history.append(line)
        else:
            run(progress, line)
        progress.observe(after)

    return progress


def run(progress: Progress, line: str) -> None:
    shown = page(*(["Orders", "Shipments", "Go"] if "Go" not in line and "Close" not in line else [line.split('"')[1]] * 3))
    progress.history.append(line)
    progress.applied(parse_line(line.partition(" (")[0]), shown, entry=len(progress.history) - 1)


def is_told(progress: Progress) -> bool:
    return any(note.startswith(TOLD) for note in progress.planning())


def back_and_forth(rounds: int, ages: Sequence[int] = (1, 1, 2, 2)) -> list[Step]:
    steps = []
    for turn in range(rounds):
        steps += [(SHIPMENTS, shipments(4 * turn + 2)), (ORDERS, orders(4 * turn + 4, ages[turn]))]

    return steps


def test_a_round_trip_between_the_same_pages_is_told_although_a_clock_and_an_age_move_on() -> None:
    progress = follow(back_and_forth(3), orders(0))

    assert is_told(progress)
    assert not progress.report.error


def test_the_planner_is_told_the_steps_it_repeats_and_the_places_it_has_already_opened() -> None:
    pickups = 'press #3 (button "Carrier Pickups")', page("Orders", "Shipments", "Schedule")

    note = follow([pickups, *back_and_forth(4)], orders(0)).planning()[0]

    assert note.count("\n") == 0
    assert note == GOING_ROUND.format(steps='button "Shipments", button "Orders"',
                                      places='button "Carrier Pickups", button "Shipments"')


def test_a_control_whose_own_name_shows_an_age_is_the_same_step() -> None:
    steps = [step for age in (1, 2, 2, 3) for step in (
        (f'press #3 (button "Note, {age} min")', details(0)), (CLOSE, orders(age, age)))]

    assert is_told(follow(steps, orders(0)))


@pytest.mark.parametrize("lost", ["1:56:04 AM", "02/11/26"])
def test_a_clock_or_a_date_that_some_reads_miss_does_not_make_a_place_new(lost: str) -> None:
    steps = []
    for turn, (line, after) in enumerate(back_and_forth(3)):
        steps.append((line, replace(after, texts=[*after.texts[:1], *([lost] if turn % 3 else []), *after.texts[2:]])))

    assert is_told(follow(steps, orders(0)))


@pytest.mark.parametrize("redrawn", ["opened 4 min ago", "1:56:04 AM UTC"])
def test_a_text_with_a_figure_that_some_reads_miss_does_not_make_a_place_new(redrawn: str) -> None:
    steps = [(line, replace(after, texts=[*after.texts, *([redrawn] if turn // 2 % 3 else [])]))
             for turn, (line, after) in enumerate(back_and_forth(3, ages=(1, 1, 1)))]

    assert is_told(follow(steps, orders(0)))


def test_opening_one_numbered_page_after_another_is_no_circle() -> None:
    steps = [step for number in range(4) for step in (
        (SHIPMENTS, page("Orders", "Shipments", texts=[f"Order {number}: {'ABCD'[number]} lamp"])), (ORDERS, orders(0)))]

    assert not is_told(follow(steps, orders(0)))


def test_two_rounds_are_not_yet_a_circle() -> None:
    assert not is_told(follow(back_and_forth(2), orders(0)))


def test_a_turn_told_that_it_goes_in_circles_is_asked_to_think() -> None:
    assert is_called_for([], follow(back_and_forth(3), orders(0)).planning(), None)


def test_a_screen_seen_again_in_a_circle_does_not_extend_the_task() -> None:
    progress = Progress(Report("en", ""), [], None)
    progress.observe(orders(0))
    extends = []
    for line, after in back_and_forth(4, ages=(1, 2, 2, 3)):
        run(progress, line)
        progress.observe(after)
        extends.append(progress.has_new_effect)

    assert extends[3]
    assert not any(extends[5:])


def test_a_reply_that_goes_round_by_itself_is_stopped_at_the_third_round() -> None:
    assert follow(back_and_forth(3, ages=(1, 2, 2)), orders(0)).cycle_steps == 6
    assert follow(back_and_forth(2, ages=(1, 2)), orders(0)).cycle_steps == 0


def test_opening_a_new_place_ends_the_circle() -> None:
    elsewhere = 'press #3 (button "Rates")', page("Orders", "Shipments", "Compare")

    assert not is_told(follow([*back_and_forth(3), elsewhere], orders(0)))


def test_another_step_that_does_something_where_it_is_done_ends_the_circle() -> None:
    other = 'press #3 (button "Go")'
    count = [(PRESS, page("Go", texts=["5 pieces"])) for _ in range(4)]

    assert is_told(follow([*back_and_forth(3), (other, orders(30, 2))], orders(0)))
    assert not is_told(follow([*back_and_forth(3), (other, orders(30, 9))], orders(0)))
    assert not is_told(follow(count, page("Go", texts=["5 pieces"])))


def test_a_waited_step_is_told_as_any_other() -> None:
    steps = [step for line, after in back_and_forth(3) for step in ((line, after), (WAITED, after))]

    assert is_told(follow(steps, orders(0)))


def test_waiting_alone_is_no_circle() -> None:
    assert not is_told(follow([(WAITED, orders(second)) for second in range(12)], orders(0)))


@pytest.mark.parametrize(("waits", "error"), [(True, ""), (False, STUCK)])
def test_a_circle_ends_a_task_only_when_it_does_not_wait_between_the_rounds(waits: bool, error: str) -> None:
    steps = [step for line, after in back_and_forth(3, ages=(1, 1, 1))
             for step in (((line, after), (WAITED, after)) if waits else ((line, after),))]

    assert follow(steps, orders(0)).report.error == error


@pytest.mark.parametrize("waits", [True, False])
def test_a_step_done_three_times_on_one_screen_runs_again_only_in_a_task_that_waits(waits: bool) -> None:
    same = page("Go", texts=["Queued"])
    others = ('press #2 (button "Shipments")', 'press #1 (button "Orders")')
    steps = [step for line in (PRESS, others[0], PRESS, others[1], PRESS)
             for step in (((line, same), (WAITED, same)) if waits else ((line, same),))]

    progress = follow(steps, same)

    assert progress.can_run(parse_line("press #1"), page("Go", "Go", "Go")) is waits


def counting(count: int) -> Snapshot:
    return page(f"{119 - count} Arming", "Details", texts=["Sensors"])


def details(_: int) -> Snapshot:
    return page("Close", texts=["Window"])


def rounds_with_waits(count: int, looks_away: bool) -> list[Step]:
    steps = []
    for turn in range(count):
        steps += [('press #2 (button "Shipments")', details(turn)), (CLOSE, counting(2 * turn + 1))]
        if looks_away:
            steps.append((WAITED, counting(2 * turn + 2)))

    return steps


def test_a_count_that_also_moves_while_nothing_is_done_does_not_hide_a_circle() -> None:
    first = [(WAITED, counting(0)), (WAITED, counting(0))]
    moves_alone = [(WAITED, counting(1)), (WAITED, counting(2))]

    assert not is_told(follow([*first, *rounds_with_waits(3, looks_away=False)], counting(0)))
    assert is_told(follow([*moves_alone, *rounds_with_waits(3, looks_away=False)], counting(0)))


def test_a_count_that_only_moves_late_after_its_own_step_is_not_taken_for_a_clock() -> None:
    steps = []
    for turn in range(1, 6):
        steps += [('press #2 (button "Shipments")', details(turn)), (CLOSE, page("Add", texts=[f"{turn - 1} pieces"])),
                  (WAITED, page("Add", texts=[f"{turn} pieces"]))]

    assert not is_told(follow(steps, page("Add", texts=["0 pieces"])))


@pytest.mark.parametrize("screen", [
    lambda turn: page("Go", texts=[f"Score: {turn}"]),
    lambda turn: page("Go", texts=[f"{turn}", "12"]),
    lambda turn: page("Go", f"Page {turn} of 40"),
    lambda turn: page("Go", *(f"Entry {index}" for index in range(turn))),
    lambda turn: page("Go", texts=[f"Entry {index}" for index in range(turn)]),
    lambda turn: Snapshot({"pid": 1}, elements=[Element(1, "AXSlider", "slider", "Size", value=str(turn))]),
])
def test_what_the_steps_move_is_progress(screen: Screen) -> None:
    assert not is_told(follow([(PRESS, screen(turn)) for turn in range(1, 9)], screen(0)))


def test_records_worked_through_one_by_one_are_progress() -> None:
    steps = []
    for turn in range(6):
        steps += [('press #2 (button "Shipments")', page("Close", texts=[f"Invoice {1300 + turn}"])),
                  (CLOSE, page("Pending", "Open", texts=[f"{40 - turn} left"]))]

    assert not is_told(follow(steps, page("Pending", "Open", texts=["41 left"])))


def test_the_same_form_filled_with_another_text_is_progress() -> None:
    form = Snapshot({"pid": 1}, elements=[Element(1, "AXTextField", "textfield", "Name")])
    steps = [step for name in "abcde" for step in ((f'type #1 "{name}"', form), (CLOSE, form))]

    assert not is_told(follow(steps, form))


def test_rows_with_the_same_name_opened_one_after_the_other_are_progress() -> None:
    rows = page("Go", "Go", "Go", "Go")
    steps = [step for row in (1, 2, 3) for step in ((f'press #{row} (button "Go")', details(0)), (CLOSE, rows))]

    assert not is_told(follow(steps, rows))


def test_a_named_count_still_stops_in_a_task_that_waits() -> None:
    tabs = page("Go", texts=["Tabs"])
    progress = Progress(Report("en", "open 3 tabs"), [], None)
    progress.observe(tabs)
    for _ in range(3):
        run(progress, "key cmd+t")
        progress.history.append(WAITED)
        progress.observe(tabs)

    assert not progress.can_run(parse_line("key cmd+t"), tabs)
