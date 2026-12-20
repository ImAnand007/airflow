from __future__ import annotations

import pytest

from runtime import longtask, look
from runtime.actions import parse, parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, Result
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import FrontContext, Report, Session


class Planner:
    cloud = True

    def __init__(self, replies, cost=0.0):
        self.replies, self.turns, self.last, self.cost = list(replies), [], Call(), cost

    def plan(self, lang, transcript, snap, history, notes=None, picture=None, system=None):
        self.turns.append({"picture": picture, "history": list(history)})
        self.last = Call(provider="fake", model="fake", cost_usd=self.cost)
        yield from parse(self.replies.pop(0) if self.replies else "done")


class Selector:
    cloud = False

    def __init__(self, reply):
        self.reply, self.last = reply, Call()

    def plan(self, lang, transcript, snap, history):
        yield from parse(self.reply)


class Hands:
    dry_run = False

    def __init__(self):
        self.stop, self.ran = StopFlag(), []

    def run(self, action, snap, lang, wait=True):
        self.ran.append(action.line())
        return Result(DONE, action.line())


class Quiet:
    def __init__(self):
        self.pumped = []

    def pump(self, seconds):
        self.pumped.append(seconds)


def board() -> Snapshot:
    return Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 3}, window="Chess", elements=[
        Element(i, "AXButton", "button", f"Control {i}", frame=[10.0 * i, 10.0, 30.0, 30.0], handle=f"b{i}") for i in range(1, 12)])


class BoardSession(Session):
    seeing = False
    advancing = True
    watches = None
    generation = settle_s = 0
    log = staticmethod(lambda message: None)

    def __init__(self, brain: Planner | Selector, rounds: int = 3) -> None:
        self.brain, self.ex, self.reader = brain, Hands(), Quiet()
        self.max_rounds = rounds

    def _budget(self, rounds: int) -> longtask.Budget:
        limits = {"rounds": 40, "pictures": 40, "longest_s": 600, "most_usd": 0.5, "wait_s": 0.25, "most_waits": 3}
        return longtask.Budget(rounds, self.max_pictures, limits=limits)

    def _read_front(self, heard: object) -> Snapshot:
        shown = board()
        shown.texts = [f"Counter: {len(self.ex.ran) if self.advancing else 0}"]
        return shown

    def _picture_enabled(self) -> bool:
        return self.seeing

    def _take_picture(self, snapshot: Snapshot) -> look.Picture:
        return look.Picture("data:image/jpeg;base64,AAAA", 1, 600, 400, 1.0)

    def _where(self, snapshot: Snapshot, cloud: bool, front: FrontContext | None = None) -> str:
        return ""

    def _write(self, report: Report) -> None:
        return None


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
    assert len(session.brain.turns) == 3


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


def test_a_step_that_failed_does_not_count_towards_a_loop() -> None:
    class Failing(Hands):
        def run(self, action, snap, lang, wait=True):
            self.ran.append(action.line())
            return Result("failed", action.line(), detail="no such element")

    session = BoardSession(Planner(["press #4"] * 6), rounds=5)
    session.ex = Failing()

    report = session.handle("press it", "en")

    assert len(session.ex.ran) == 5 and not report.repeated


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
