from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.effects import Effect
from runtime.result import DONE, FAILED, Result
from runtime.snapshot import Snapshot
from runtime.world.again import Repetition, repetition
from runtime.world.learn import learn
from runtime.world.perform import Performer
from runtime.world.program import Halted
from runtime.world.record import Trace
from runtime.world.schema import Outcome, Performed, World
from tests.world.episodes import FINDER, NOTES, episode, lines, step
from tests.world.mac import Mac, control, field, screen

OPEN = step('open_app "Finder"', FINDER, 'button "New"', 'row "Lists"')
GO_TO_THE_LIST = step('press row "Lists"', FINDER, 'textfield "Add"')
NEW = step('press button "New"', FINDER, 'textfield "Name"', 'button "Create"')
SHEET = (NEW, step('type textfield "Name" "Milk"'), step('press button "Create"', FINDER, 'row "Milk"', 'button "Share"'))
LINE = (step('type textfield "Add" "Milk"'), step('key enter on textfield "Add"', FINDER, 'row "Milk"'))
LIST = screen('button "New"', 'row "Lists"', 'row "Milk"')


def again(line: str, steps: tuple[Performed | None, ...], front: Snapshot, *items: tuple[Performed, ...]) -> Repetition:
    return repetition(parse_line(line), Trace(steps=list(steps), items=list(items)), front)


def item(line: str, steps: tuple[Performed | None, ...], front: Snapshot) -> list[str]:
    return lines(step.action for step in again(line, steps, front).item)


def written(done: Repetition) -> list[str]:
    return lines(done.world.skills["again"].steps)


def test_the_item_begins_with_the_control_that_led_to_its_field_and_not_with_the_way_there() -> None:
    assert item('again "Milk" "Eggs"', (OPEN, GO_TO_THE_LIST, *SHEET), LIST) == lines(step.action for step in SHEET)


def test_the_item_begins_with_its_field_when_that_is_still_there_and_empty() -> None:
    front = screen('button "New"', 'row "Lists"', field('textfield "Add"'), 'row "Milk"')

    assert item('again "Milk" "Eggs"', (OPEN, GO_TO_THE_LIST, *LINE), front) == lines(step.action for step in LINE)


def test_a_form_that_still_shows_the_last_item_is_not_written_over() -> None:
    front = screen('button "New"', 'checkbox "Urgent"', field('textfield "Name"', value="Milk"), 'button "Create"')
    urgent = step('press checkbox "Urgent"')

    assert item('again "Milk" "Eggs"', (OPEN, NEW, urgent, *SHEET[1:]), front)[0] == 'press button "New"'
    with pytest.raises(Halted, match="not where the last item began"):
        again('again "Milk" "Eggs"', (urgent, *SHEET[1:]), front)


def test_a_window_that_was_in_the_way_only_the_first_time_is_not_closed_again() -> None:
    closing = replace(step('press button "Cancel"'), is_aside=True)

    assert item('again "Milk" "Eggs"', (OPEN, closing, *SHEET), screen('row "Milk"')) == lines(
        step.action for step in (OPEN, *SHEET))


def test_a_row_the_next_item_does_not_have_repeats_nothing() -> None:
    rename = (step('press row "a.txt"'), step('press button "Rename"', FINDER, 'textfield "Name"'),
              step('type textfield "Name" "b.txt"'), step('key enter on textfield "Name"', FINDER, 'row "b.txt"'))
    line = 'again "a.txt" "c.txt" "b.txt" "d.txt"'

    assert len(item(line, (OPEN, *rename), screen('row "b.txt"', 'row "c.txt"', 'button "Rename"'))) == 4
    with pytest.raises(Halted):
        again(line, rename, screen('row "b.txt"', 'button "Rename"'))


def test_only_the_last_of_two_items_done_by_hand_is_repeated() -> None:
    eggs = (NEW, step('type textfield "Name" "Eggs"'), step('press button "Create"', FINDER, 'row "Eggs"'))

    assert item('again "Eggs" "Bread"', (OPEN, *SHEET, *eggs), LIST) == lines(step.action for step in eggs)
    with pytest.raises(Halted, match="not clear"):
        again('again "Milk" "Bread"', (OPEN, *SHEET, *eggs), LIST)


@pytest.mark.parametrize("steps, line, reason", [
    ((*SHEET[:2], None), 'again "Milk" "Eggs"', "can run again"),
    ((NEW, None, *SHEET[1:]), 'again "Milk" "Eggs"', "not where the last item began"),
    (SHEET, 'again "Tea" "Eggs"', "used every old value"),
    (SHEET, 'again "Milk" "Eggs" "Tea" "Jam"', "used every old value"),
    ((*SHEET, step('open_app "Notes"', NOTES)), 'again "Milk" "Eggs"', "more than one app"),
    ((), 'again "Milk" "Eggs"', "used every old value"),
])
def test_an_item_that_cannot_be_repeated_as_a_whole_is_not_repeated_in_part(steps, line, reason) -> None:
    with pytest.raises(Halted, match=reason):
        again(line, steps, LIST)


def test_values_are_replaced_as_whole_words_in_names_and_texts_and_never_in_keys() -> None:
    steps = (step("key cmd+n", FINDER, 'textfield "Title"'), step('type "n 1 of 10"'), step('press button "Add N"'))

    done = again('again "n" "m" "1" "2"', steps, screen())

    assert written(done) == ["key cmd+n", 'type "{value_0} {value_1} of 10"', 'press button "Add {value_0}"']
    assert done.line.line() == 'run "again" "m" "2"'


def test_a_longer_value_is_found_before_the_shorter_one_it_begins_with() -> None:
    done = again('again "Milk" "Eggs" "Milk 2" "Eggs 3"', (step('open_url "https://a.example/Milk"'), step('type "Milk 2"')),
                 screen())

    assert written(done) == ['open_url "https://a.example/{value_0}"', 'type "{value_1}"']


def test_each_repetition_is_an_item_of_its_own_and_the_first_one_may_still_be_named() -> None:
    eggs = (NEW, step('type textfield "Name" "Eggs"'), SHEET[2])
    trace = Trace(steps=[*SHEET])
    trace.repeated(parse_line('again "Milk" "Eggs"'), SHEET, Outcome(Result(DONE, ""), eggs))
    trace.steps.append(step('press button "Share"'))

    assert repetition(parse_line('again "Eggs" "Bread"'), trace, LIST).item == eggs
    assert repetition(parse_line('again "Milk" "Bread"'), trace, LIST).item == SHEET


def test_an_item_repeated_before_is_not_written_over_the_text_a_failed_one_left() -> None:
    note = (step('type textarea "Message" "Milk"'), step('key enter on textarea "Message"', FINDER, 'row "Milk"'))
    trace = Trace(steps=[*note])
    trace.repeated(parse_line('again "Milk" "Eggs"'), note, Outcome(Result(FAILED, "")))

    with pytest.raises(Halted, match="not where the last item began"):
        repetition(parse_line('again "Milk" "Bread"'), trace, screen(field('textarea "Message"', value="Eggs")))


def run_again(mac: Mac, line: str, steps: tuple[Performed, ...]) -> Outcome:
    done = again(line, steps, mac.shown)
    performer = Performer(mac, mac.look, mac.pump, lambda: mac.now, mac.stopped)

    return performer.perform(done.line, done.world, "en")


def test_an_item_waits_for_its_own_controls_and_is_seen_to_work() -> None:
    mac = Mac(LIST)
    mac.on('press button "New"', (0.8, screen(field('textfield "Name"'), 'button "Create"', dialog="sheet")))
    mac.on('press button "Create"', (0.4, screen('button "New"', 'button "Share"', 'row "Milk"', 'row "Eggs"')))

    outcome = run_again(mac, 'again "Milk" "Eggs"', SHEET)

    assert mac.ran == ['press button "New"', 'type textfield "Name" "Eggs"', 'press button "Create"']
    assert outcome.is_verified and outcome.result.effect is Effect.VERIFIED


def test_text_is_not_typed_before_what_the_step_brought_up_is_there() -> None:
    steps = (step("key cmd+n", FINDER, 'button "Clear"'), step('type "Milk"'))
    mac = Mac(screen(field('textarea "Note"', value="Milk")))
    mac.on("key cmd+n", (2.0, screen(field('textarea "Note"'), 'button "Clear"')))

    run_again(mac, 'again "Milk" "Eggs"', steps)

    assert mac.ran == ["key cmd+n", 'type "Eggs"'] and mac.ran_at[1] >= 2.0


@pytest.mark.parametrize("is_on, ran", [(True, []), (False, ['press checkbox "Eggs"'])])
def test_a_switch_is_left_in_the_state_the_last_item_left_its_own_in(is_on, ran) -> None:
    mac = Mac(screen(control('checkbox "Milk"', selected=True), control('checkbox "Eggs"', selected=is_on)))
    mac.on('press checkbox "Eggs"', (0.1, screen(control('checkbox "Eggs"', selected=True))))

    outcome = run_again(mac, 'again "Milk" "Eggs"', (step('press checkbox "Milk"', state="on"),))

    assert outcome.is_verified and mac.ran == ran


def test_a_new_value_that_makes_a_step_risky_stops_before_it() -> None:
    mac = Mac(screen('button "Send"', 'button "Mark"'))

    outcome = run_again(mac, 'again "Mark" "Send"', (step('press button "Mark"'),))

    assert mac.ran == [] and outcome.result.risk == "send"


def test_what_is_learned_from_a_list_is_one_item_with_its_values_as_parameters() -> None:
    trace = Trace(steps=[*SHEET])
    trace.repeated(parse_line('again "Milk" "Eggs"'), SHEET, Outcome(Result(DONE, ""), SHEET))
    trace.step(parse_line('press button "Share"'), screen('button "Share"'), Result(DONE, ""))

    world, (skill,) = learn(World(), episode("add milk and eggs", *trace.steps, values=tuple(trace.values)))

    assert lines(skill.steps) == ['press button "New"', 'type textfield "Name" "{name}"', 'press button "Create"']
    assert world.requests == ()


def test_a_control_that_was_a_value_is_a_parameter_and_no_value_is_stored() -> None:
    steps = (step('press tab "Tasks"'), step('press checkbox "Water plants"', state="on"), None,
             step('press button "Share"', FINDER, 'button "Copy Tea"', 'button "Close"'))

    world, (skill,) = learn(World(), episode("tick them all", *steps, values=("Water plants", "Tea")))

    assert lines(skill.steps) == ['press tab "Tasks"', 'press checkbox "{checkbox}"']
    assert "Tea" not in str(world) and "Water plants" not in str(world)
