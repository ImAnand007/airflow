from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import preferences
from runtime import target as command_target
from runtime.executor import DONE, FAILED, NOOP, STALE, STOPPED
from runtime.result import Result
from runtime.stop import TapHealth
from runtime.takeover import TakeoverWatcher
from tests.actions.background_fakes import FakeEvents
from tests.support.focus_batch import (
    LeasedHands,
    LeasedQuiet,
    foreground_setup,
    front_requests,
    run_batch,
)
from tests.support.focus_fakes import FINDER, MUSIC, NOTES, Hands


@pytest.fixture(autouse=True)
def clean_target() -> Iterator[None]:
    command_target.clear()
    yield
    command_target.clear()


@pytest.fixture
def background(tmp_path) -> Iterator[None]:
    preferences.save(preferences.Preferences(background=True), str(tmp_path / "settings.json"))
    try:
        yield
    finally:
        preferences.reset()


def test_four_foreground_actions_in_a_batch_share_one_activation_and_handback(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    outcome, results = run_batch(instance, ["press #1"] * 4)

    assert outcome == "done" and [result.status for result in results] == [DONE] * 4
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]
    assert reader.ax.front_pid == MUSIC["pid"] and hands.moves == [(300.0, 200.0)]


def test_stop_mid_batch_stops_without_refocusing_or_giving_the_pointer_back(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def stop_before_second(index: int) -> None:
        if index == 2:
            instance.stop.set()

    outcome, results = run_batch(instance, ["press #1"] * 4, before=stop_before_second)

    assert outcome == "interrupted" and [result.status for result in results] == [DONE, STOPPED]
    assert reader.ax.front_pid == NOTES["pid"] and hands.moves == []
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]


def test_pointer_movement_mid_batch_stops_without_refocusing_or_giving_the_pointer_back(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def move_after_first(index: int, _result: Result) -> None:
        if index == 1:
            hands.idle_in_seconds = 0.0
            hands.position = (10.0, 10.0)
            instance.clock.advance(0.05)

    outcome, results = run_batch(instance, ["press #1"] * 4, move_after_first)

    assert outcome.startswith("failed") and [result.status for result in results] == [DONE, STOPPED]
    assert reader.ax.front_pid == NOTES["pid"] and hands.moves == []
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]


def test_a_modal_change_mid_batch_is_stale_and_yields_without_handback_or_refocus(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def open_a_sheet_after_first(index: int, _result: Result) -> None:
        if index == 1:
            reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedWindow"] = "sheet"
            reader.ax.nodes["sheet"] = {"AXRole": "AXSheet", "AXParent": "win"}

    outcome, results = run_batch(instance, ["press #1"] * 4, open_a_sheet_after_first)

    assert outcome.startswith("failed") and [result.status for result in results] == [DONE, STALE]
    assert reader.ax.front_pid == NOTES["pid"] and hands.moves == []
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]


def test_a_released_lease_is_never_reacquired_after_a_third_app_takes_the_front(background) -> None:
    reader = foreground_setup()
    reader.by_pid[int(FINDER["pid"])] = FINDER
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def release_then_switch(index: int, _result: Result) -> None:
        if index == 1:
            instance.clock.advance(0.25)
            instance.scheduler.fire_due()
            reader.ax.front_pid = int(FINDER["pid"])

    outcome, results = run_batch(instance, ["press #1"] * 4, release_then_switch)

    assert outcome.startswith("failed") and [result.status for result in results] == [DONE, FAILED]
    assert reader.ax.front_pid == FINDER["pid"]
    assert hands.moves == [(300.0, 200.0)]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]


def test_a_third_app_mid_batch_is_refused_without_refocusing_or_touching_it(background) -> None:
    reader = foreground_setup()
    reader.by_pid[int(FINDER["pid"])] = FINDER
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def switch_to_finder(index: int, _result: Result) -> None:
        if index == 1:
            reader.ax.front_pid = int(FINDER["pid"])

    outcome, results = run_batch(instance, ["press #1"] * 4, switch_to_finder)

    assert outcome.startswith("failed") and results[1].status == FAILED
    assert reader.ax.front_pid == FINDER["pid"] and hands.moves == []
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]


def test_the_two_second_limit_releases_the_lease_without_refocusing(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def expire_after_first(index: int, _result: Result) -> None:
        if index == 1:
            instance.clock.advance(2.0)
            instance.scheduler.fire_due()

    outcome, results = run_batch(instance, ["press #1"] * 4, expire_after_first)

    assert outcome.startswith("failed") and results[1].status == FAILED
    assert reader.ax.front_pid == MUSIC["pid"] and hands.moves == [(300.0, 200.0)]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]


def test_the_takeover_watcher_stays_armed_between_batch_actions(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)
    watcher = TakeoverWatcher(instance.stop, clock=instance.clock)
    watcher.ok = True
    watcher.health = TapHealth(lambda: True)
    instance.takeover = watcher
    armed_in_gap = []

    def press_key_in_gap(index: int, _result: Result) -> None:
        if index == 1:
            armed_in_gap.append(watcher._armed)
            watcher._on_event("key", object())

    outcome, results = run_batch(instance, ["press #1"] * 2, press_key_in_gap)

    assert armed_in_gap == [True] and not watcher._armed
    assert outcome == "interrupted" and [result.status for result in results] == [DONE]
    assert reader.ax.front_pid == NOTES["pid"] and hands.moves == []
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]


def test_a_slow_action_stops_at_the_lease_deadline_and_gives_the_front_back_once(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def slow_second_action(index: int, _result: Result) -> None:
        if index == 1:
            hands.after_click = lambda: instance.clock.advance(2.0)

    outcome, results = run_batch(instance, ["press #1"] * 4, slow_second_action)

    assert outcome.startswith("failed") and [result.status for result in results] == [DONE, STOPPED]
    assert reader.ax.front_pid == MUSIC["pid"] and hands.moves == [(300.0, 200.0)]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]


def test_background_process_delivery_runs_first_without_activating_the_window(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)
    events = FakeEvents()
    events.on_click = lambda: reader.ax.nodes["b"].update(AXTitle="Listo")
    instance.pid_events = events

    outcome, results = run_batch(instance, ["press #1", "key cmd+s"])

    assert outcome == "done" and [result.status for result in results] == [DONE, DONE]
    assert front_requests(reader) == [] and reader.ax.front_pid == MUSIC["pid"]
    assert hands.clicks == [] and hands.moves == [] and events.keys == [("cmd+s", NOTES["pid"])]


def test_an_exception_mid_batch_still_hands_the_front_back_once(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def raise_after_first(index: int, _result: Result) -> None:
        if index == 1:
            raise RuntimeError("action failed")

    with pytest.raises(RuntimeError):
        run_batch(instance, ["press #1"] * 4, raise_after_first)

    assert reader.ax.front_pid == MUSIC["pid"] and hands.moves == [(300.0, 200.0)]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]


def test_a_single_action_batch_keeps_per_action_activation_and_handback(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    outcome, results = run_batch(instance, ["press #1"])

    assert outcome == "done" and results[0].status == DONE
    assert "brought to the front for this" in results[0].detail
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]


def test_a_batch_without_window_proof_keeps_per_action_activation_and_handback(background) -> None:
    reader = foreground_setup(number=None)
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    outcome, results = run_batch(instance, ["press #1", "press #1"])

    assert outcome == "done" and [result.status for result in results] == [DONE, DONE]
    assert len(front_requests(reader)) == 4 and reader.ax.front_pid == MUSIC["pid"]


@pytest.mark.parametrize("number", [77, None])
def test_a_batch_pinned_to_the_foreground_does_not_steal_focus_before_its_first_borrow(background, number) -> None:
    reader = foreground_setup(number=number)
    reader.by_pid[int(FINDER["pid"])] = FINDER
    reader.ax.front_pid = int(NOTES["pid"])
    command_target.clear()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def switch_after_done(index: int, _result: Result) -> None:
        if index == 1:
            reader.ax.front_pid = int(FINDER["pid"])

    outcome, results = run_batch(instance, ["done", "press #1"], switch_after_done, ensure_pin=True)

    assert outcome.startswith("failed") and [result.status for result in results] == [NOOP, STOPPED]
    assert reader.ax.front_pid == FINDER["pid"] and front_requests(reader) == [] and hands.clicks == []


def test_a_double_click_stops_between_clicks_when_the_lease_expires(background) -> None:
    reader = foreground_setup()
    hands = LeasedHands()
    instance = LeasedQuiet(reader, hands)
    hands.after_first_click = lambda: instance.clock.advance(2.05)

    outcome, results = run_batch(instance, ["open #1 10 10", "done"])

    assert outcome.startswith("failed") and results[0].status == STOPPED
    assert len(hands.clicks) == 1


def test_a_trailing_done_after_the_lease_deadline_succeeds(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def expire_after_press(index: int, _result: Result) -> None:
        if index == 1:
            instance.clock.advance(2.0)

    outcome, results = run_batch(instance, ["press #1", "done"], expire_after_press)

    assert outcome == "done" and [result.status for result in results] == [DONE, NOOP]
    assert reader.ax.front_pid == MUSIC["pid"] and hands.clicks == [(120.0, 110.0)]
