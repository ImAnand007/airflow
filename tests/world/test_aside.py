from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.result import DONE, Result
from runtime.snapshot import NO_WINDOW, Element, Snapshot
from runtime.world.learn import learn
from runtime.world.record import Trace
from runtime.world.schema import World
from tests.world.episodes import FINDER, NOTES, episode, lines, step

APP = {"bundle_id": NOTES[0], "name": NOTES[1]}
CANCEL = Element(1, "AXButton", "button", "Cancel", handle="cancel")
CHOOSER = Snapshot(APP, "Open", [CANCEL])
EMPTY = Snapshot(APP, stats={"window": {"error": NO_WINDOW}})
EDITOR = Snapshot(APP, "Untitled", [Element(1, "AXButton", "button", "Bold", handle="bold")])
SAVE = step('type textfield "Title" "Trips"', NOTES)


def _pressed(before: Snapshot, after: Snapshot, *earlier: object) -> bool:
    trace = Trace(steps=list(earlier))
    trace.step(Action("press", target=1), before, Result(DONE, ""))
    trace.saw(after)

    return trace.steps[-1].is_aside


@pytest.mark.parametrize(("before", "after", "earlier", "is_aside"), [
    (CHOOSER, EMPTY, (), True),
    (CHOOSER, EMPTY, (step('open_app "Notes"', NOTES),), True),
    (Snapshot(APP, "", [CANCEL], dialog="sheet"), Snapshot(APP, "", []), (), True),
    (Snapshot(APP, "", [CANCEL], dialog="sheet", scope="sheet"), EDITOR, (), True),
    (CHOOSER, EMPTY, (step("key cmd+o", NOTES),), False),
    (CHOOSER, EMPTY, (None,), False),
    (CHOOSER, EDITOR, (), False),
    (Snapshot(APP, "", [CANCEL], dialog="dialog"), Snapshot({"bundle_id": FINDER[0]}, "Files", []), (), False),
], ids=["chooser", "opened app", "sheet", "sheet read alone", "its own dialog", "gap", "led somewhere", "led to another app"])
def test_only_closing_what_was_open_before_the_task_is_aside(before: Snapshot, after: Snapshot,
                                                            earlier: tuple[object, ...], is_aside: bool) -> None:
    assert _pressed(before, after, *earlier) is is_aside


def test_a_window_that_was_in_the_way_is_not_part_of_the_skill_and_the_request_waits_for_a_clean_run() -> None:
    trace = Trace()
    trace.step(Action("press", target=1), CHOOSER, Result(DONE, ""))
    trace.saw(EMPTY)
    task = episode("make a note named Trips", trace.steps[0], step("key cmd+n", NOTES), SAVE)

    world, (skill,) = learn(World(), task)

    assert lines(skill.steps) == ["key cmd+n", 'type textfield "Title" "{title}"']
    assert world.requests == ()


def test_a_window_in_the_way_does_not_lose_the_request_that_was_learned_without_it() -> None:
    known, (skill,) = learn(World(), episode("make a note named Milk", step("key cmd+n", NOTES),
                                             step('type textfield "Title" "Milk"', NOTES)))
    closing = replace(step('press button "Cancel"', NOTES), is_aside=True)
    task = episode("make a note named Trips", closing, step("key cmd+n", NOTES), SAVE,
                   ran=(f'run "{skill.name}" "Trips"',))

    world, created = learn(known, task)

    assert created == () and world.requests == known.requests != ()
