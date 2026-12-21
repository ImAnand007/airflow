from __future__ import annotations

import pytest

from runtime.actions import parse
from runtime.snapshot import Snapshot
from runtime.turnwaits import TurnWaits

TOLD, ANSWERED = Snapshot({}, texts=["your move"]), Snapshot({}, texts=["the other side moved"])


def _replies(*replies: str, now: Snapshot = ANSWERED) -> list[list[str]]:
    turns = TurnWaits(lambda: now)

    return [[action.verb for action in turns.lines(iter(parse(reply)), TOLD)] for reply in replies]


@pytest.mark.parametrize("alone", ["wait", ""])
def test_an_answer_that_came_while_the_planner_thought_is_looked_at_and_the_next_one_waited_for(alone: str) -> None:
    replies = _replies("press #1\npress #2", alone, "press #3\npress #4")

    assert replies == [["press", "press"], ["look"], ["press", "press", "wait"]]


def test_a_wait_for_a_screen_that_did_not_change_stays_a_wait() -> None:
    assert _replies("press #1", "wait", "press #2", now=TOLD) == [["press"], ["wait"], ["press"]]


def test_nothing_is_added_while_the_planner_never_waited_alone() -> None:
    assert _replies("key left", "key up", "key down\nwait") == [["key"], ["key"], ["key", "wait"]]


def test_a_wait_that_follows_no_move_says_nothing_about_another_side() -> None:
    assert _replies("press #1\nlook", "wait", "key left") == [["press", "look"], ["wait"], ["key"]]


@pytest.mark.parametrize("last", ["press #1\nwait", "press #1\nlook", "press #1\ndone", "press #1\nread"])
def test_only_a_reply_that_ends_in_a_move_waits(last: str) -> None:
    assert _replies("press #1", "wait", last)[-1] == [line.split()[0] for line in last.splitlines()]
