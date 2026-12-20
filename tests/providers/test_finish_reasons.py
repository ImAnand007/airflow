from __future__ import annotations

import json
import time

import pytest

from runtime.completions import actions_from_stream
from runtime.planner import Call


def data_line(event: object) -> str:
    return "data: " + json.dumps(event)


def a_reply(reason: object, *, ends_with_marker: bool = True) -> list[str]:
    lines = [data_line({"choices": [{"delta": {"content": "key cmd+n\npress #12"}, "finish_reason": reason}]}), ""]
    if ends_with_marker:
        lines += ["data: [DONE]", ""]

    return lines


def run(lines: list[str]) -> Call:
    call = Call()
    list(actions_from_stream(lines, call, time.perf_counter()))

    return call


@pytest.mark.parametrize("reason", ["stop", "end_turn", "stop_sequence", "eos", "completed"])
def test_a_complete_reply_keeps_its_last_line_whatever_the_vendor_calls_its_end(reason: str) -> None:
    call = run(a_reply(reason))

    assert call.text == "key cmd+n\npress #12"
    assert call.cut is False
    assert call.errors == []


@pytest.mark.parametrize("reason", ["length", "content_filter", "error"])
def test_a_cut_reply_never_runs_its_unfinished_line(reason: str) -> None:
    call = run(a_reply(reason))

    assert call.text == "key cmd+n\npress #12"
    assert call.cut is True
    assert "unfinished line not run" in call.errors[-1]


def test_a_stream_that_ends_without_its_marker_is_a_cut_reply() -> None:
    call = run(a_reply(None, ends_with_marker=False))

    assert call.cut is True


def test_a_reply_that_states_no_reason_and_closes_properly_is_a_normal_end() -> None:
    call = run(a_reply(None))

    assert call.cut is False
