from __future__ import annotations

import threading
from dataclasses import dataclass

import pytest

from runtime.focus import FocusRefusal
from tests.support.focus_borrow import (
    FakeClock,
    ManualScheduler,
    Safety,
    foreground_target,
    front_requests,
    make_scope,
    pinned_reader,
)
from tests.support.focus_fakes import FINDER, MUSIC, NOTES, Hands


@dataclass
class RefusingTarget:
    pid: int
    window: object
    window_number: int

    def bring_forward(self, reader: object, timeout: float = 1.0, *, can_activate=None) -> bool:
        return False


def test_a_missing_window_proof_refuses_activation() -> None:
    reader, _ = pinned_reader()
    target = foreground_target(number=None)
    hands, clock = Hands(), FakeClock()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope.using(target) as decision:
        assert not decision.is_allowed and decision.refusal == FocusRefusal.NO_WINDOW_PROOF

    assert front_requests(reader) == [] and hands.moves == []


def test_a_modal_sheet_change_ends_the_borrow_without_refocus_or_restore() -> None:
    reader, target = pinned_reader()
    hands, clock = Hands(), FakeClock()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope:
        with scope.using(target) as first:
            assert first.is_allowed
        reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedWindow"] = "sheet"
        reader.ax.nodes["sheet"] = {"AXRole": "AXSheet", "AXParent": "win"}
        hands.position = (120.0, 80.0)
        with scope.using(target) as second:
            assert not second.is_allowed and second.refusal == FocusRefusal.MODAL_CHANGE

    assert reader.ax.front_pid == NOTES["pid"] and hands.moves == []
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]


def test_a_changed_window_of_the_same_app_is_not_reused() -> None:
    reader, target = pinned_reader()
    other_window = foreground_target(number=78)
    hands, clock = Hands(), FakeClock()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope:
        with scope.using(target) as first:
            assert first.is_allowed
        reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedWindow"] = "other"
        reader.ax.nodes["other"] = {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow",
                                    "AXWindowNumber": 78}
        with scope.using(other_window) as second:
            assert not second.is_allowed and not second.is_reused

    assert reader.ax.front_pid == NOTES["pid"]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]


def test_a_closed_target_window_yields_without_refocus_or_restore() -> None:
    reader, target = pinned_reader()
    hands, clock = Hands(), FakeClock()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope:
        with scope.using(target) as first:
            assert first.is_allowed
        del reader.ax.nodes["win"]
        hands.position = (120.0, 80.0)
        with scope.using(target) as second:
            assert not second.is_allowed and second.refusal == FocusRefusal.TARGET_CLOSED

    assert reader.ax.front_pid == NOTES["pid"] and hands.moves == []
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]


def test_activation_failure_leaves_no_borrow_and_no_activation_request() -> None:
    reader, _ = pinned_reader()
    target = RefusingTarget(pid=int(NOTES["pid"]), window="win", window_number=77)
    hands, clock = Hands(), FakeClock()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope.using(target) as decision:
        assert not decision.is_allowed and decision.refusal == FocusRefusal.ACTIVATION_FAILED

    assert front_requests(reader) == []
    assert reader.ax.front_pid == MUSIC["pid"] and hands.moves == []


def test_a_third_app_taking_the_front_is_never_refocused_or_touched() -> None:
    reader, target = pinned_reader()
    reader.by_pid[int(FINDER["pid"])] = FINDER
    hands, clock = Hands(), FakeClock()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope:
        with scope.using(target) as first:
            assert first.is_allowed
        reader.ax.front_pid = int(FINDER["pid"])
        with scope.using(target) as second:
            assert not second.is_allowed and second.refusal == FocusRefusal.THIRD_APP

    assert reader.ax.front_pid == FINDER["pid"]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]
    assert hands.moves == []


def test_a_third_app_takeover_cancels_an_idle_timer_without_touching_it() -> None:
    reader, target = pinned_reader()
    reader.by_pid[int(FINDER["pid"])] = FINDER
    hands, clock = Hands(), FakeClock()
    scheduler = ManualScheduler(clock)
    scope = make_scope(reader, hands, clock, scheduler, Safety())

    with scope.using(target) as decision:
        assert decision.is_allowed
    reader.ax.front_pid = int(FINDER["pid"])
    scheduler.advance(0.25)

    assert reader.ax.front_pid == FINDER["pid"]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]
    assert hands.moves == []


def test_stop_before_the_next_action_never_refocuses_or_restores_the_pointer() -> None:
    reader, target = pinned_reader()
    hands, clock, safety = Hands(), FakeClock(), Safety()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), safety)

    with scope:
        with scope.using(target) as first:
            assert first.is_allowed
        safety.stopped = True
        with scope.using(target) as second:
            assert not second.is_allowed and second.refusal == FocusRefusal.STOPPED

    assert reader.ax.front_pid == NOTES["pid"]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]
    assert hands.moves == []


def test_stop_cancels_an_idle_timer_without_touching_anything() -> None:
    reader, target = pinned_reader()
    hands, clock, safety = Hands(), FakeClock(), Safety()
    scheduler = ManualScheduler(clock)
    scope = make_scope(reader, hands, clock, scheduler, safety)

    with scope.using(target) as decision:
        assert decision.is_allowed
    safety.stopped = True
    scheduler.advance(0.25)

    assert reader.ax.front_pid == NOTES["pid"]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]
    assert hands.moves == []


def test_input_uncertainty_cancels_the_borrow_without_refocus() -> None:
    reader, target = pinned_reader()
    hands, clock, safety = Hands(), FakeClock(), Safety()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), safety)

    with scope:
        with scope.using(target) as first:
            assert first.is_allowed
        safety.uncertain = True
        with scope.using(target) as second:
            assert not second.is_allowed and second.refusal == FocusRefusal.INPUT_UNCERTAIN

    assert reader.ax.front_pid == NOTES["pid"]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]
    assert hands.moves == []


def test_pointer_takeover_abandons_the_borrow_without_refocus_or_pointer_move() -> None:
    reader, target = pinned_reader()
    hands, clock = Hands(), FakeClock()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope:
        with scope.using(target) as first:
            assert first.is_allowed
        hands.position, hands.idle_in_seconds = (10.0, 10.0), 0.0
        clock.advance(0.05)
        with scope.using(target) as second:
            assert not second.is_allowed and second.refusal == FocusRefusal.USER_TAKEOVER

    assert reader.ax.front_pid == NOTES["pid"]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]
    assert hands.moves == []


def test_a_worker_timer_waits_for_physical_dispatch_before_handing_back() -> None:
    reader, target = pinned_reader()
    hands, clock = Hands(), FakeClock()
    scheduler = ManualScheduler(clock)
    scope = make_scope(reader, hands, clock, scheduler, Safety())
    entered, proceed = threading.Event(), threading.Event()

    def dispatch() -> None:
        with scope.using(target) as decision:
            assert decision.is_allowed
            hands.position = (120.0, 80.0)
            entered.set()
            assert proceed.wait(timeout=2.0)

    worker = threading.Thread(target=dispatch)
    worker.start()
    assert entered.wait(timeout=2.0)
    timer = threading.Thread(target=lambda: scheduler.advance(2.0))
    timer.start()
    timer.join(timeout=0.05)

    assert timer.is_alive()
    assert reader.ax.front_pid == NOTES["pid"]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]

    proceed.set()
    worker.join(timeout=2.0)
    timer.join(timeout=2.0)
    assert reader.ax.front_pid == MUSIC["pid"]
    assert hands.moves == [(300.0, 200.0)]


def test_idle_expiry_after_a_modal_change_does_not_refocus_or_restore() -> None:
    reader, target = pinned_reader()
    hands, clock = Hands(), FakeClock()
    scheduler = ManualScheduler(clock)
    scope = make_scope(reader, hands, clock, scheduler, Safety())

    with scope:
        with scope.using(target) as decision:
            assert decision.is_allowed
        hands.position = (120.0, 80.0)
        reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedWindow"] = "sheet"
        reader.ax.nodes["sheet"] = {"AXRole": "AXSheet", "AXParent": "win"}
        scheduler.advance(0.25)

    assert reader.ax.front_pid == NOTES["pid"] and hands.moves == []
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]


@pytest.mark.parametrize("change", ["modal", "window", "closed"])
def test_closing_after_the_target_is_no_longer_proven_does_not_refocus_or_restore(change: str) -> None:
    reader, target = pinned_reader()
    hands, clock = Hands(), FakeClock()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope:
        with scope.using(target) as decision:
            assert decision.is_allowed
        hands.position = (120.0, 80.0)
        if change == "modal":
            reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedWindow"] = "sheet"
            reader.ax.nodes["sheet"] = {"AXRole": "AXSheet", "AXParent": "win"}
        elif change == "window":
            reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedWindow"] = "other"
            reader.ax.nodes["other"] = {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow",
                                        "AXWindowNumber": 78}
        else:
            del reader.ax.nodes["win"]

    assert reader.ax.front_pid == NOTES["pid"] and hands.moves == []
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]
