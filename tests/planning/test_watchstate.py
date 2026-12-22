from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.longtask import MAX_REPEATS, Budget
from runtime.onwatch import Watch
from runtime.otherside import OtherSide
from runtime.progress.described import visible_goal
from runtime.progress.screen import Screen
from runtime.progress.tracker import STUCK, Progress
from runtime.replanwait import RoundState
from runtime.result import FAILED, STALE
from runtime.session import Report
from runtime.taskends import IDLE, Ending, TaskEnds
from tests.planning.test_onwatch import REQUEST
from tests.support.longtask_fakes import board
from tests.support.watch_fakes import LIMITS, PassingTime, pictured


@pytest.mark.parametrize(("status", "on_watch", "goes_on"), [
    (STALE, True, True), (STALE, False, False), (FAILED, True, False),
])
def test_only_a_line_the_moving_screen_dropped_may_miss_many_times_on_watch(
        status: str, on_watch: bool, goes_on: bool) -> None:
    report = Report(lang="en", transcript=REQUEST, actions=[{"line": "press #1", "status": status}])
    progress = Progress(report, [], None)
    if on_watch:
        progress.goes_on_watch()

    outcomes = [progress.missed(Action("press", target=1)) for _ in range(MAX_REPEATS)]

    assert all(outcomes) == goes_on
    assert report.error == ("" if goes_on else STUCK)


def _watch(clock: Callable[[], float], *, is_on: bool) -> Watch:
    progress = Progress(Report(lang="en", transcript=REQUEST), [], None)
    watch = Watch(Budget(3, 3, limits=dict(LIMITS), clock=clock), progress)
    if is_on:
        watch.waits(Action("wait", text="it happens"), board(), has_acted=False)

    return watch


def test_a_watch_lasts_as_long_as_its_time_and_looks_as_often_from_its_first_wait_to_its_last() -> None:
    budget = _watch(lambda: 0.0, is_on=True).budget

    assert budget.rounds == LIMITS["longest_s"]
    assert [budget.begin_wait() for _ in range(5)] == [LIMITS["wait_s"]] * 5


def test_a_quick_read_during_a_wait_is_remembered() -> None:
    watch = _watch(lambda: 0.0, is_on=True)
    reads = iter([board(), replace(board(), texts=["Samir declined"])])
    side = OtherSide(PassingTime(), lambda: False, watch.budget, read_window=lambda: next(reads), watch=watch)

    side.window_screen()
    side.window_screen()

    assert '"Samir declined"' in watch.notes()[0]


def test_rounds_whose_line_the_moving_screen_dropped_are_no_rounds_with_nothing_done() -> None:
    dropped = {"line": "press #1", "status": STALE}
    report = Report(lang="en", transcript=REQUEST, actions=[dropped], actions_at_fresh_replan=0)
    ending = Ending(report, [], RoundState(), is_cloud=True, had_a_line=True, ran_an_action=False)
    ends = [TaskEnds(lambda: False, _watch(lambda: 0.0, is_on=is_on)) for is_on in (True, False)]

    for _ in range(3):
        ends[0].round_ended(ending)
    assert not report.error

    for _ in range(3):
        ends[1].round_ended(ending)
    assert report.error == IDLE.format(n=3)


def test_the_planner_and_not_a_text_named_in_the_request_says_when_a_watch_ends() -> None:
    goal = visible_goal("Press add until the counter says 12", "en")
    progress = Progress(Report(lang="en", transcript=REQUEST), [], goal)
    was_awaiting = progress.awaiting_effect

    progress.goes_on_watch()

    assert was_awaiting and not progress.awaiting_effect


def test_a_task_that_is_not_on_watch_is_told_of_every_figure_that_changes() -> None:
    figures = [replace(board(), texts=[f"Move {count}"]) for count in range(2)]
    before, after = (Screen.read(snapshot, None) for snapshot in figures)
    watches = [_watch(lambda: 0.0, is_on=is_on) for is_on in (False, True)]
    sides = [OtherSide(PassingTime(), lambda: False, watch.budget, watch=watch) for watch in watches]

    assert [bool(side.news(before, after)) for side in sides] == [True, False]


@pytest.mark.parametrize(("before", "after", "is_the_same"), [
    ("43Hushgate Arming", "9Hushgate Arming", True),
    ("$28.90", "$1,029.10", True),
    ("Bid 28.84", "", False),
    ("Arming", "Armed", False),
])
def test_two_screens_say_the_same_while_only_their_figures_differ(before: str, after: str, is_the_same: bool) -> None:
    screens = [Screen.read(replace(board(), texts=[text]), None) for text in (before, after)]

    assert screens[0].says_the_same(screens[1]) == is_the_same


def test_a_control_that_is_enabled_is_no_figure() -> None:
    snapshot = board()
    enabled = Screen.read(snapshot, None)
    disabled = Screen.read(replace(snapshot, elements=[replace(snapshot.elements[0], enabled=False),
                                                       *snapshot.elements[1:]]), None)

    assert not disabled.says_the_same(enabled)


def test_pixels_that_moved_are_told_after_a_few_seconds_on_watch() -> None:
    reader = PassingTime()
    watch = _watch(lambda: reader.now, is_on=True)
    side = OtherSide(reader, lambda: False, watch.budget, watch=watch)
    side.began(Progress(Report(lang="en", transcript=REQUEST), [], None), pictured("white"))

    told = [side.picture_news(pictured("black"))]
    reader.pump(LIMITS["watch_figures_s"])
    told.append(side.picture_news(pictured("black")))

    assert told == [False, True]
