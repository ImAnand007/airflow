from __future__ import annotations

import pytest

from runtime.actions import parse
from runtime.turnwaits import TurnWaits


def _replies(*replies: str, takes_turns: bool = True) -> list[list[str]]:
    turns = TurnWaits()

    return [[action.verb for action in turns.lines(iter(parse(reply)), takes_turns)] for reply in replies]


@pytest.mark.parametrize("alone", ["wait", ""])
def test_the_answer_of_another_side_is_waited_for_once_two_turns_were_spent_on_that_alone(alone: str) -> None:
    replies = _replies("press #1", alone, "press #2", alone, "press #3\npress #4")

    assert replies[2] == ["press"] and replies[-1] == ["press", "press", "wait"]


def test_one_page_that_was_slow_to_load_adds_no_wait() -> None:
    assert _replies("press #1", "wait", "press #2", "key tab")[2:] == [["press"], ["key"]]


def test_a_task_with_no_turns_never_gets_a_wait() -> None:
    assert _replies("press #1", "wait", "press #2", "wait", "press #3", takes_turns=False)[-1] == ["press"]


def test_a_wait_that_follows_no_move_does_not_count() -> None:
    assert _replies("press #1\nwait", "wait", "press #1\nlook", "wait", "key left")[-1] == ["key"]


@pytest.mark.parametrize("last", ["press #1\nwait", "press #1\nlook", "press #1\ndone", "press #1\nread"])
def test_only_a_reply_that_ends_in_a_move_waits(last: str) -> None:
    replies = _replies("press #1", "wait", "press #2", "wait", last)

    assert replies[-1] == [line.split()[0] for line in last.splitlines()]


@pytest.mark.parametrize("timed", ["wait 0.8", "wait #1 350 729"])
def test_a_wait_that_only_times_the_next_line_is_not_a_turn_lost(timed: str) -> None:
    replies = _replies("press #1", f"{timed}\npress #2", f"{timed}\npress #2", f"{timed}\npress #2")

    assert replies[-1] == ["wait", "press"]
