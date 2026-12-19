"""The witness's judge over scripted timelines: every disturbance, detected or not, and what a task accepts."""
from __future__ import annotations

import pytest

from benchmark.background.acceptance import accept, stray_focus_changes
from benchmark.background.judge import judge
from benchmark.background.limits import SAMPLE_INTERVAL_IN_SECONDS
from benchmark.background.schema import WindowSighting
from tests.support.witness_fakes import (JUMP, OTHER, REST, TARGET, blind, bring_forward, declared_switch,
                           new_focused_window_in_the_users_app, pointer_drift, pointer_jitter, pointer_jump, quiet,
                           raised_without_activation, steal_after_a_declared_switch, steal_between_samples,
                           steal_of_one_sample, steal_seen_by_both, two_bring_forwards, undeclared_switch,
                           unreadable_moments)


def test_a_quiet_watch_is_clean():
    verdict = judge(quiet().timeline())

    assert verdict.clean and verdict.samples_taken == 50
    assert accept(verdict, needs_front=False) == (True, "")


def test_a_steal_of_one_sample_is_two_focus_changes_and_twenty_milliseconds_away():
    verdict = judge(steal_of_one_sample().timeline())

    assert [change.kind for change in verdict.focus_changes] == ["app", "app"]
    assert verdict.focus_changes[0].after == TARGET.describe()
    assert verdict.longest_away_in_seconds == pytest.approx(SAMPLE_INTERVAL_IN_SECONDS)
    assert accept(verdict, needs_front=False)[0] is False


def test_a_steal_between_two_samples_is_caught_by_the_activation_history():
    verdict = judge(steal_between_samples().timeline())

    assert [change.kind for change in verdict.focus_changes] == ["activation between samples"]
    assert verdict.away_intervals[0].pids == (TARGET.pid,) and verdict.away_intervals[0].returned
    assert not verdict.clean


def test_without_an_activation_history_a_steal_between_two_samples_is_not_seen_and_the_verdict_says_so():
    verdict = judge(steal_between_samples(has_activation_history=False).timeline())

    assert verdict.clean and verdict.has_activation_history is False


def test_a_pointer_that_jitters_under_the_tolerance_is_not_a_move():
    assert judge(pointer_jitter().timeline()).pointer_moves == ()


def test_a_pointer_jump_is_one_move_from_where_it_was_to_where_it_went():
    moves = judge(pointer_jump().timeline()).pointer_moves

    assert len(moves) == 1 and moves[0].before == REST and moves[0].after == JUMP


def test_a_slow_drift_past_the_tolerance_is_caught():
    assert len(judge(pointer_drift().timeline()).pointer_moves) == 2


def test_a_switch_the_user_declared_is_theirs():
    verdict = judge(declared_switch().timeline())

    assert verdict.clean


def test_a_switch_nobody_declared_is_a_steal_that_never_came_back():
    verdict = judge(undeclared_switch().timeline())

    assert len(verdict.focus_changes) == 1 and verdict.away_intervals[0].returned is False


def test_after_a_declared_switch_the_new_app_is_the_users_and_a_steal_from_it_is_caught():
    verdict = judge(steal_after_a_declared_switch().timeline())

    assert [change.after for change in verdict.focus_changes] == [TARGET.describe(), OTHER.describe()]
    assert verdict.away_intervals[0].pids == (TARGET.pid,)


def test_a_bring_forward_that_returns_is_one_interval_with_the_time_it_took():
    verdict = judge(bring_forward().timeline())

    assert len(verdict.forward_intervals) == 1
    interval = verdict.forward_intervals[0]
    assert interval.away.returned and interval.away.seconds == pytest.approx(0.2) and interval.pointer_back
    assert accept(verdict, needs_front=True) == (True, "")
    assert accept(verdict, needs_front=False)[0] is False
    assert stray_focus_changes(verdict, needs_front=True) == ()


def test_a_bring_forward_that_never_gives_the_front_back_fails():
    verdict = judge(bring_forward(returns=False).timeline())

    assert verdict.forward_intervals[0].away.returned is False
    assert accept(verdict, needs_front=True) == (
        False, "the user's app did not come back to the front after the bring-forward")


def test_a_bring_forward_that_leaves_the_pointer_where_it_clicked_says_so():
    verdict = judge(bring_forward(pointer_back=False).timeline())

    assert verdict.forward_intervals[0].pointer_back is False
    assert accept(verdict, needs_front=True)[0] is True


def test_two_bring_forwards_where_one_is_expected_fail():
    ok, why = accept(judge(two_bring_forwards().timeline()), needs_front=True)

    assert ok is False and why == "expected one bring-forward, saw 2"


def test_a_task_that_needs_the_front_but_never_takes_it_fails():
    ok, why = accept(judge(quiet().timeline()), needs_front=True)

    assert ok is False and why == "expected one bring-forward, saw 0"


def test_a_window_raised_over_the_users_without_activating_its_app_is_caught():
    verdict = judge(raised_without_activation().timeline())

    assert [change.kind for change in verdict.focus_changes] == ["key window", "key window"]
    assert verdict.away_intervals == () and not verdict.clean


def test_a_new_focused_window_in_the_users_app_is_caught():
    verdict = judge(new_focused_window_in_the_users_app().timeline())

    assert [change.kind for change in verdict.focus_changes] == ["focused window"]


def test_moments_the_front_app_cannot_be_read_are_counted_and_not_taken_for_changes():
    verdict = judge(unreadable_moments().timeline())

    assert verdict.clean and verdict.unreadable_samples == 3


def test_a_blind_witness_fails_its_task_instead_of_passing_it():
    ok, why = accept(judge(blind().timeline()), needs_front=False)

    assert ok is False and "could not read the front app in 30 of 30 samples" in why


def test_a_steal_seen_by_the_samples_and_the_history_is_counted_once():
    verdict = judge(steal_seen_by_both().timeline())

    assert [change.kind for change in verdict.focus_changes] == ["app", "app"]
    assert len(verdict.away_intervals) == 1


def test_a_window_is_the_same_by_its_number_or_else_by_owner_and_title():
    numbered = WindowSighting(1, 5, "a")
    assert numbered.is_same_window(WindowSighting(1, 5, "a renamed"))
    assert not numbered.is_same_window(WindowSighting(1, 6, "a"))
    assert WindowSighting(1, None, "a").is_same_window(WindowSighting(1, 6, "a"))
    assert not WindowSighting(1, None, "a").is_same_window(WindowSighting(2, None, "a"))
