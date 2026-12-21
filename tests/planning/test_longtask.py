from __future__ import annotations

import pytest

from runtime import longtask
from runtime.actions import parse_line
from runtime.axtree import Snapshot
from runtime.executor import DONE, Result
from runtime.progress.tracker import STUCK, Progress
from runtime.session_types import Report

from tests.support.longtask_fakes import BoardSession, Hands, Planner, Selector, board


def test_a_request_goes_no_further_than_its_turns() -> None:
    session = BoardSession(Planner([f"press #{i}" for i in range(1, 9)]))

    session.handle("play a game", "en")

    assert session.ex.ran == ["press #1", "press #2", "press #3"]


def test_a_request_the_planner_calls_long_goes_on_until_it_is_done() -> None:
    planner = Planner(["long\npress #1"] + [f"press #{i}" for i in range(2, 9)] + ["done"])
    session = BoardSession(planner)

    report = session.handle("play a game", "en")

    assert session.ex.ran == [f"press #{i}" for i in range(1, 9)] and report.finished
    assert "up to 40 turns" in planner.turns[1]["history"][0]


def test_done_cannot_finish_a_long_task_on_an_unchanged_board() -> None:
    session = BoardSession(Planner(["long\npress #1", "wait", "done"]))
    session.advancing = False

    report = session.handle("play a game", "en")

    assert not report.finished and report.error and report.no_effect_steps == 1
    assert len(session.brain.turns) == 4


def test_the_local_selector_cannot_make_a_request_long() -> None:
    session = BoardSession(Selector("long\npress #1"))

    session.handle("play a game", "en")

    assert session.ex.ran == ["press #1"]


def test_a_planner_that_waits_is_asked_again_after_a_moment_and_told_so_in_one_line() -> None:
    planner = Planner(["press #1", "wait", "wait", "press #2\ndone"])
    session = BoardSession(planner, rounds=8)

    report = session.handle("play a game", "en")

    assert session.ex.ran == ["press #1", "press #2"] and report.finished and not report.waited
    assert session.reader.pumped.count(0.25) == 2
    assert [line for line in planner.turns[3]["history"] if line.startswith("wait")] == [longtask.WAITED.format(n=2)]


def test_waiting_ends_when_nothing_comes() -> None:
    planner = Planner(["wait"] * 10)
    session = BoardSession(planner, rounds=20)

    report = session.handle("play a game", "en")

    assert len(planner.turns) == 4 and report.note == longtask.NOTHING_CAME and not report.finished


def test_a_wait_of_the_local_selector_still_means_the_sentence_is_unfinished() -> None:
    session = BoardSession(Selector("wait"))

    report = session.handle("open the", "en")

    assert report.waited and session.reader.pumped == []


def test_a_long_request_ends_when_it_has_cost_what_it_may() -> None:
    planner = Planner(["long\npress #1"] + [f"press #{i}" for i in range(2, 12)], cost=0.2)
    session = BoardSession(planner)

    report = session.handle("play a game", "en")

    assert len(planner.turns) == 3 and report.note == longtask.COST_LIMIT.format(dollars=0.5)


def test_after_a_click_on_a_point_of_a_picture_the_next_turn_sees_what_came_of_it() -> None:
    planner = Planner(["look", "press #1 300 200", "press #1 320 200", "press #2", "press #3\ndone"])
    session = BoardSession(planner, rounds=8)
    session.seeing = True

    report = session.handle("play a game", "en")

    assert [turn["picture"] is not None for turn in planner.turns] == [True, True, True, True, True]
    assert report.pictures == 5


def test_a_wait_after_a_click_by_sight_still_sees_the_next_turn() -> None:
    planner = Planner(["look", "press #1 300 200", "wait", "done"])
    session = BoardSession(planner, rounds=8)
    session.seeing = True

    session.handle("play a game", "en")

    assert [turn["picture"] is not None for turn in planner.turns] == [True, True, True, True]


def test_a_step_run_three_times_on_a_screen_that_says_the_same_is_a_loop():
    assert longtask.is_looping([("press #4", 7)] * 3, "press #4", 7)
    assert longtask.is_looping([("press #4", 7), ("key tab", 8), ("press #4", 7), ("key tab", 8), ("press #4", 7)], "press #4", 7)


def test_the_same_step_on_a_screen_that_changed_is_the_task_going_on():
    assert not longtask.is_looping([("press #4", 1), ("press #4", 2), ("press #4", 3)], "press #4", 4)
    assert not longtask.is_looping([("press #4", 7)] * 3 + [(f"press #{i}", 7) for i in range(10, 20)], "press #4", 7)


def test_a_command_shortcut_run_three_times_in_a_row_on_a_changing_screen_stops() -> None:
    planner = Planner(["long\nkey cmd+n"] + ["key cmd+n"] * 8)
    session = BoardSession(planner)

    report = session.handle("open a new document", "en")

    assert session.ex.ran == ["key cmd+n"] * 4
    assert report.repeated == "key cmd+n" and report.error == STUCK
    assert any("same command shortcut ran 3 times" in line for line in planner.turns[-1]["history"])


def test_a_button_pressed_again_and_again_on_a_changing_screen_is_not_a_loop() -> None:
    planner = Planner(["long\npress #1"] + ["press #1"] * 5 + ["done"])
    session = BoardSession(planner)

    report = session.handle("Orion", "en")

    assert report.finished and session.ex.ran == ["press #1"] * 6


def test_a_long_task_never_gets_more_rounds_than_its_time_ceiling_holds() -> None:
    budget = longtask.Budget(4, 16, limits={"rounds": 300, "longest_s": 120.0})

    budget.lengthen()

    assert budget.rounds == 120


def test_what_the_screen_says_changes_with_a_text_or_a_name_and_not_with_a_frame():
    said = longtask.signature(board())
    moved = board()
    moved.elements[0].frame = [400.0, 400.0, 30.0, 30.0]
    renamed = board()
    renamed.elements[0].label = "Other"
    with_text = board()
    with_text.texts = ["Counter: 3"]

    assert longtask.signature(moved) == said
    assert longtask.signature(renamed) != said and longtask.signature(with_text) != said


def test_pressing_the_same_button_while_the_screen_counts_up_goes_on_until_done() -> None:
    planner = Planner(["long\npress #1"] + ["press #1"] * 11 + ["done"])
    session = BoardSession(planner)

    report = session.handle("press Add until the counter says 12", "en")

    assert session.ex.ran == ["press #1"] * 12 and report.finished and not report.repeated


def test_a_long_history_is_shown_by_its_first_and_last_lines():
    history = [f"press #{i}" for i in range(200)]

    shown = longtask.shown(history, keep=80)

    assert len(shown) == 81 and shown[:6] == history[:6] and shown[-1] == history[-1]
    assert shown[6] == longtask.EARLIER.format(n=120)
    assert longtask.shown(history[:50]) == history[:50]


def test_long_and_wait_are_lines_with_no_arguments():
    assert parse_line("long").verb == "long" and parse_line("wait").line() == "wait"
    with pytest.raises(Exception):
        parse_line("long 3")


def test_a_drag_on_the_same_points_again_and_again_ends_the_request_whatever_each_one_reported() -> None:
    class Dragging(Hands):
        def run(self, action, snap, lang, wait=True):
            self.ran.append(action.line())
            return Result(DONE, action.line(), detail="moved 100 points")

    planner = Planner(["long\ndrag #1 300 700 300 600"] + ["drag #1 300 700 300 600"] * 10)
    session = BoardSession(planner)
    session.advancing = False
    session.ex = Dragging()

    report = session.handle("play a game", "en")

    assert len(session.ex.ran) == 3 and report.repeated == "drag #1 300 700 300 600"


def test_a_step_that_fails_three_times_in_a_row_counts_as_repetition() -> None:
    class Failing(Hands):
        def run(self, action, snap, lang, wait=True):
            self.ran.append(action.line())
            return Result("failed", action.line(), detail="no such element")

    session = BoardSession(Planner(["press #4"] * 6), rounds=5)
    session.ex = Failing()

    report = session.handle("press it", "en")

    assert session.ex.ran == ["press #4"] * 3
    assert report.repeated == "press #4" and report.error == STUCK


def test_different_steps_that_fail_are_not_a_repetition() -> None:
    class Failing(Hands):
        def run(self, action, snap, lang, wait=True):
            self.ran.append(action.line())
            return Result("failed", action.line(), detail="no such element")

    session = BoardSession(Planner(["press #4", "press #5"] * 3), rounds=5)
    session.ex = Failing()

    report = session.handle("press it", "en")

    assert len(session.ex.ran) == 5 and not report.repeated


def test_a_step_that_goes_stale_three_times_in_a_row_counts_as_repetition() -> None:
    report = Report(lang="en", transcript="edit")
    progress = Progress(report, [], None)

    assert progress.missed(parse_line("paste")) and progress.missed(parse_line("paste"))
    assert not progress.missed(parse_line("paste"))

    assert report.repeated == "paste" and report.error == STUCK


def test_a_step_that_runs_after_failing_starts_the_count_again() -> None:
    report = Report(lang="en", transcript="edit")
    progress = Progress(report, [], None)
    snapshot = board()
    progress.observe(snapshot)
    failing = parse_line("press #4")
    assert progress.missed(failing) and progress.missed(failing)

    progress.applied(failing, snapshot)

    assert progress.missed(failing) and not report.repeated


class BusyBoard(BoardSession):
    reads = 0
    ready_at = 4

    def _read_front(self, heard: object) -> Snapshot:
        self.reads += 1
        shown = board()
        shown.elements[0].enabled = not self.ex.ran or self.reads >= self.ready_at
        shown.texts = [f"Counter: {int(self.reads >= self.ready_at)}"]
        return shown


def test_the_next_turn_is_planned_once_the_control_that_was_pressed_is_no_longer_busy() -> None:
    session = BusyBoard(Planner(["press #1", "done"]), rounds=4)

    session.handle("press Add", "en")

    assert session.reads == 4 and session.reader.pumped.count(0.25) == 2


def test_a_control_that_stays_disabled_is_waited_for_only_a_moment() -> None:
    session = BusyBoard(Planner(["press #1", "done"]), rounds=4)
    session.ready_at = 1000
    session.monotonic = iter(range(0, 10_000, 2)).__next__

    report = session.handle("press Add", "en")

    assert report.finished and session.reader.pumped.count(0.25) <= 2


def test_a_tab_that_became_the_one_showing_changes_what_the_screen_says():
    before, after = board(), board()
    after.elements[0].selected = True

    assert longtask.signature(before) != longtask.signature(after)
