from __future__ import annotations

from collections.abc import Callable

import pytest

from runtime import settling
from runtime.actions import Action
from runtime.effects import Effect
from runtime.executor import DONE, FAILED, Result
from runtime.replanwait import ReplanWait, RoundState, is_same_app_change
from runtime.safety import StopFlag
from runtime.snapshot import Element, Snapshot
from tests.support.settling import Reader, Watch, snapshot

WAITS = settling.Waits(poll_s=0.01, quiet_s=0.02, watch_quiet_s=0.08, first_s=0.3, maximum_s=0.2)


class Clock:
    def __init__(self, read_cost: float = 0.0) -> None:
        self.seconds = 0.0
        self.read_cost = read_cost

    def now(self) -> float:
        return self.seconds

    def pump(self, seconds: float) -> None:
        self.seconds += max(0.0, seconds)

    def read(self, screen: Snapshot) -> Snapshot:
        self.seconds += self.read_cost

        return screen


class SleepingWatch:
    alive = True

    def __init__(self, said: str, sleeps: tuple[float, ...] = ()) -> None:
        self.said, self.sleeps = said, sleeps

    def settle(self, mark: int, *, first_s: float, quiet_s: float, timeout_s: float,
               sleep: Callable[[float], None]) -> str:
        for seconds in self.sleeps:
            sleep(seconds)

        return self.said


def screen(label: str) -> Snapshot:
    return Snapshot(app={"bundle_id": "test", "pid": 1}, window="w",
                    elements=[Element(1, "AXButton", "button", label, handle="b")])


def settle_helper(clock: Clock, read: Callable[[], Snapshot]) -> settling.Settle:
    return settling.Settle(WAITS, read, clock.pump, lambda: False, clock.now, 0.08, 0.15, 0.08)


def test_a_verified_effect_needs_success_to_skip_the_settle() -> None:
    verified = Result(DONE, "press #1", effect=Effect.VERIFIED)
    failed = Result(FAILED, "press #1", effect=Effect.VERIFIED)
    stale = Result("stale", "press #1", effect=Effect.VERIFIED)

    assert settling.verified_success(verified)
    assert not settling.verified_success(failed)
    assert not settling.verified_success(stale)


@pytest.mark.parametrize("detail", ["selected", "named in its window", "the effect was read back", ""])
@pytest.mark.parametrize("effect", [None, Effect.UNCERTAIN, Effect.UNCHANGED, Effect.PARTIAL])
def test_a_detail_string_never_certifies_an_unverified_effect(detail: str, effect: Effect | None) -> None:
    result = Result(DONE, "press #1", detail, effect=effect)

    assert not settling.verified_success(result)


def test_a_read_back_line_still_reads_and_measures_the_read() -> None:
    clock = Clock(read_cost=0.02)
    current = screen("changed")

    fresh, spent = settle_helper(clock, lambda: clock.read(current)).before_next(
        screen("original"), None, read_back=True)

    assert fresh is current and spent == pytest.approx(0.02)


def test_a_watch_wait_before_the_next_line_is_measured() -> None:
    clock = Clock()
    current = screen("changed")
    watch = SleepingWatch("quiet", sleeps=(0.08,))

    fresh, spent = settle_helper(clock, lambda: current).before_next(
        screen("original"), (watch, 7), read_back=False)

    assert fresh is current and spent == pytest.approx(0.08)


def test_confirming_two_reads_uses_the_bounded_clock_and_counts_the_wait() -> None:
    clock = Clock()
    screens = [screen("changed"), screen("changed")]

    def read() -> Snapshot:
        return screens.pop(0) if len(screens) > 1 else screens[0]

    fresh, spent = settle_helper(clock, read).before_next(
        screen("original"), (SleepingWatch("moving"), 7), read_back=False)

    assert fresh is screens[0] and spent == pytest.approx(clock.now())
    assert spent <= 0.08 + 0.15 + 0.08


def test_a_stop_during_a_watch_wait_prevents_another_pump_or_read() -> None:
    clock = Clock()
    stopped = {"now": False}
    reads: list[Snapshot] = []

    def pump(seconds: float) -> None:
        clock.pump(seconds)
        stopped["now"] = True

    def read() -> Snapshot:
        reads.append(screen("changed"))
        return reads[-1]

    helper = settling.Settle(WAITS, read, pump, lambda: stopped["now"], clock.now, 0.08, 0.15, 0.08)
    watch = SleepingWatch("moving", sleeps=(0.1, 0.1))

    fresh, spent = helper.before_next(screen("original"), (watch, 7), read_back=False)

    assert fresh.elements[0].label == "original"
    assert not reads and spent == pytest.approx(0.1)


def test_a_slow_app_is_read_until_it_changes_and_holds_still() -> None:
    clock = Clock()
    screens = [screen("a"), screen("a"), screen("b"), screen("b"), screen("b")]

    def read() -> Snapshot:
        return screens.pop(0) if len(screens) > 1 else screens[0]

    fresh, spent = settle_helper(clock, read).before_next(screen("a"), None, read_back=False)

    assert fresh is not None and fresh.elements[0].label == "b"
    assert 0.0 < spent < WAITS.maximum_s


def test_a_mixed_round_with_one_unverified_action_does_not_skip_the_settle() -> None:
    state = RoundState()
    current = snapshot()

    state.record_action(Action("press", target=1), None, is_browser=False, snapshot=current, read_back=True)
    state.record_action(Action("press", target=2), None, is_browser=False, snapshot=current, read_back=False)

    assert not state.read_back


def test_an_unverified_action_before_a_verified_one_does_not_skip_the_settle() -> None:
    state = RoundState()
    current = snapshot()

    state.record_action(Action("press", target=1), None, is_browser=False, snapshot=current, read_back=False)
    state.record_action(Action("press", target=2), None, is_browser=False, snapshot=current, read_back=True)

    assert not state.read_back


def test_a_non_direct_action_drops_the_previous_signature() -> None:
    state = RoundState()
    current = snapshot(labels=("Save",))

    state.record_action(Action("press", target=1), None, is_browser=False, snapshot=current, read_back=True)
    state.record_action(Action("press", target=2), None, is_browser=False, snapshot=None, read_back=False)

    assert state.signature_before is None


@pytest.mark.parametrize("case", ["navigation", "app_key", "browser", "dialog", "context_menu", "scope"])
def test_navigation_browser_modal_and_switching_shortcuts_stay_conservative(case: str) -> None:
    state = RoundState()
    current = snapshot()
    action = Action("press", target=1)
    browser = False
    if case == "navigation":
        action = Action("open_app", text="Notes")
    elif case == "app_key":
        action = Action("key", text="cmd+tab")
    elif case == "browser":
        browser = True
    elif case == "dialog":
        current.dialog = "sheet"
    elif case == "context_menu":
        current.context_menu = True
    else:
        current.scope = "sheet"
    watch = SleepingWatch("quiet")

    state.record_action(action, (watch, 7), is_browser=browser, snapshot=current, read_back=True)

    assert not state.read_back and not state.can_wait_for_quiet
    assert not is_same_app_change(action, current, is_browser=browser)


@pytest.mark.parametrize("key", ["shift+cmd+tab", "shift+command+tab", "tab+cmd+shift"])
def test_an_app_switch_shortcut_is_recognised_in_any_modifier_order(key: str) -> None:
    assert not is_same_app_change(Action("key", text=key))


def test_a_reordered_non_switching_shortcut_stays_a_same_app_change() -> None:
    assert is_same_app_change(Action("key", text="shift+cmd+n"))


@pytest.mark.parametrize("case", ["failed", "risky", "fallback"])
def test_a_non_direct_action_without_a_snapshot_never_ends_on_the_watch(case: str) -> None:
    reader, state, watch = Reader(), RoundState(), Watch("quiet")
    state.record_action(Action("press", target=1), (watch, 11), is_browser=False,
                        snapshot=None, read_back=False)

    spent = ReplanWait(0.35, {}, clock=lambda: reader.seconds).finish_round(
        reader, state, cloud=True, stopped=lambda: False)

    assert not state.can_wait_for_quiet and watch.asked == []
    assert reader.pumps == [0.35] and spent == pytest.approx(0.35)
