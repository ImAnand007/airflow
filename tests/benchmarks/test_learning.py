from __future__ import annotations

import os
from dataclasses import replace

import pytest

from benchmark.learning.report import worsened
from benchmark.learning.run import CONDITIONS, compare, conclude
from benchmark.learning.schema import Comparison, Condition, Measure
from runtime.world.limits import STEP

UNCHANGED = Condition("repeated")
MOVED = Condition("changed", is_changed=True, may_miss=True)
PLANNED = Measure(is_done=True, planner_turns=3, steps=4, seconds=4.0)


@pytest.fixture(scope="module")
def comparisons() -> list[Comparison]:
    return compare(turn_seconds=1.0)


def learned_turns(comparisons: list[Comparison], condition: str) -> dict[str, int]:
    return {one.task: one.learned.planner_turns for one in comparisons if one.condition.name == condition}


def test_no_task_gets_worse_with_learning(comparisons: list[Comparison]) -> None:
    assert all(one.without.is_done and one.learned.is_done for one in comparisons)
    assert conclude(comparisons) == 0


def test_a_repeated_task_takes_fewer_planner_turns_with_learning(comparisons: list[Comparison]) -> None:
    repeated = [one for one in comparisons if one.condition.name == "repeated"]

    assert all(one.learned.planner_turns < one.without.planner_turns for one in repeated)
    assert all(one.saved_seconds > 0 for one in repeated)


def test_other_values_and_a_moved_control_need_no_planner(comparisons: list[Comparison]) -> None:
    assert learned_turns(comparisons, "other value")["typed name"] == 0
    assert learned_turns(comparisons, "changed")["number"] == 0


def test_a_message_is_never_sent_without_the_planner(comparisons: list[Comparison]) -> None:
    assert all(learned_turns(comparisons, condition.name)["message"] > 0 for condition in CONDITIONS)


def test_a_renamed_control_is_learned_again(comparisons: list[Comparison]) -> None:
    assert learned_turns(comparisons, "changed")["typed name"] > 0
    assert learned_turns(comparisons, "changed, again")["typed name"] == 0


def test_two_runs_give_the_same_numbers_and_leave_the_environment_alone(comparisons: list[Comparison]) -> None:
    before = dict(os.environ)

    assert compare(turn_seconds=1.0) == comparisons
    assert dict(os.environ) == before


@pytest.mark.parametrize(("condition", "learned", "reason"), [
    (UNCHANGED, replace(PLANNED, is_done=False), "not done"),
    (UNCHANGED, replace(PLANNED, planner_turns=4), "more planner turns"),
    (UNCHANGED, replace(PLANNED, seconds=4.1), "slower"),
    (MOVED, replace(PLANNED, seconds=4.1 + STEP.still), "slower"),
    (MOVED, replace(PLANNED, seconds=4.0 + STEP.still), ""),
])
def test_a_task_that_got_worse_fails_the_benchmark(condition: Condition, learned: Measure, reason: str) -> None:
    comparison = Comparison("task", condition, PLANNED, learned)

    assert worsened(comparison) == reason
    assert conclude([comparison]) == bool(reason)
