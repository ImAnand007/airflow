from __future__ import annotations

import json
import time

import pytest

from runtime.completions import StreamFailure, actions_from_stream
from runtime.planner import Call


def data_line(event: object) -> str:
    return "data: " + json.dumps(event)


def run(lines: list[str], call: Call | None = None) -> tuple[list[str], Call]:
    active_call = call if call is not None else Call()
    actions = [action.line() for action in actions_from_stream(lines, active_call, time.perf_counter())]
    return actions, active_call


def test_usage_only_frames_after_stop_are_accepted_before_done() -> None:
    lines = [
        data_line({"choices": [{"delta": {"content": "key cmd+n\npress #12"}, "finish_reason": "stop"}]}),
        "",
        data_line({"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3}}),
        "",
        data_line({"choices": [{"delta": {}, "finish_reason": None}],
                   "usage": {"prompt_tokens": 8, "completion_tokens": 4}}),
        "",
        "data: [DONE]",
        "",
    ]

    actions, call = run(lines)

    assert actions == ["key cmd+n", "press #12"]
    assert not call.cut
    assert call.errors == []
    assert call.usage_reported and call.prompt_tokens == 8 and call.completion_tokens == 4


def test_usage_only_frames_after_length_are_accepted_and_keep_the_cut() -> None:
    lines = [
        data_line({"choices": [{"delta": {"content": "key cmd+n\npress #1"}, "finish_reason": "length"}]}),
        "",
        data_line({"choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 2}}),
        "",
        "data: [DONE]",
        "",
    ]

    actions, call = run(lines)

    assert actions == ["key cmd+n"]
    assert call.cut
    assert call.usage_reported and call.prompt_tokens == 5 and call.completion_tokens == 2
    assert "unfinished line not run" in call.errors[-1]


def test_content_and_finish_reason_in_the_same_frame_are_accepted() -> None:
    lines = [
        data_line({"choices": [{"delta": {"content": "done"}, "finish_reason": "stop"}]}),
        "",
        "data: [DONE]",
        "",
    ]

    actions, call = run(lines)

    assert actions == ["done"]
    assert not call.cut


def test_a_repeated_identical_finish_reason_keeps_the_terminal_state() -> None:
    lines = [
        data_line({"choices": [{"delta": {"content": "done"}, "finish_reason": "stop"}]}),
        "",
        data_line({"choices": [{"delta": {}, "finish_reason": "stop"}]}),
        "",
        "data: [DONE]",
        "",
    ]

    actions, call = run(lines)

    assert actions == ["done"]
    assert not call.cut


def test_conflicting_finish_reason_after_length_does_not_run_the_buffered_action() -> None:
    call = Call()
    lines = [
        data_line({"choices": [{"delta": {"content": "key cmd+n\npress #1"}}]}),
        "",
        data_line({"choices": [{"delta": {}, "finish_reason": "length"}]}),
        "",
        data_line({"choices": [{"delta": {}, "finish_reason": "stop"}]}),
        "",
        "data: [DONE]",
        "",
    ]

    actions: list[str] = []
    with pytest.raises(StreamFailure):
        for action in actions_from_stream(lines, call, time.perf_counter()):
            actions.append(action.line())

    assert actions == ["key cmd+n"]
    assert call.text == "key cmd+n\npress #1"


@pytest.mark.parametrize("first_reason, later_reason", [
    ("length", "stop"),
    ("error", "stop"),
    ("stop", "length"),
    ("stop", "error"),
    ("length", "error"),
    ("stop", "content_filter"),
])
def test_a_conflicting_finish_reason_fails_closed(first_reason: str, later_reason: str) -> None:
    lines = [
        data_line({"choices": [{"delta": {"content": "done"}, "finish_reason": first_reason}]}),
        "",
        data_line({"choices": [{"delta": {}, "finish_reason": later_reason}]}),
        "",
        "data: [DONE]",
        "",
    ]

    with pytest.raises(StreamFailure):
        list(actions_from_stream(lines, Call(), time.perf_counter()))


@pytest.mark.parametrize("reason", ["stop", "length", "error"])
def test_content_after_a_finish_reason_does_not_run_the_buffered_action(reason: str) -> None:
    call = Call()
    lines = [
        data_line({"choices": [{"delta": {"content": "key cmd+n\npress #1"}, "finish_reason": reason}]}),
        "",
        data_line({"choices": [{"delta": {"content": "2\ndone\n"}}]}),
        "",
        "data: [DONE]",
        "",
    ]

    actions: list[str] = []
    with pytest.raises(StreamFailure):
        for action in actions_from_stream(lines, call, time.perf_counter()):
            actions.append(action.line())

    assert actions == ["key cmd+n"]
    assert call.text == "key cmd+n\npress #1"


def test_a_malformed_later_finish_reason_fails_closed() -> None:
    lines = [
        data_line({"choices": [{"delta": {"content": "done"}, "finish_reason": "stop"}]}),
        "",
        data_line({"choices": [{"delta": {}, "finish_reason": 3}]}),
        "",
        "data: [DONE]",
        "",
    ]

    with pytest.raises(StreamFailure):
        list(actions_from_stream(lines, Call(), time.perf_counter()))


@pytest.mark.parametrize("content", [
    3,
    {"type": "text", "text": "done"},
    [{"type": "image_url", "text": "done"}],
    [{"type": "text", "text": 3}],
])
def test_malformed_content_after_a_finish_reason_fails_closed(content: object) -> None:
    lines = [
        data_line({"choices": [{"delta": {"content": "done"}, "finish_reason": "stop"}]}),
        "",
        data_line({"choices": [{"delta": {"content": content}}]}),
        "",
        "data: [DONE]",
        "",
    ]

    with pytest.raises(StreamFailure):
        list(actions_from_stream(lines, Call(), time.perf_counter()))


@pytest.mark.parametrize("event", [
    {"choices": {}},
    {"choices": [{"delta": {}}, {"delta": {}}]},
    {"choices": [{}]},
    {"choices": ["not a choice"]},
    {"choices": [{"delta": "not a delta"}]},
])
def test_malformed_frames_after_a_finish_reason_fail_closed(event: object) -> None:
    lines = [
        data_line({"choices": [{"delta": {"content": "done"}, "finish_reason": "stop"}]}),
        "",
        data_line(event),
        "",
        "data: [DONE]",
        "",
    ]

    with pytest.raises(StreamFailure):
        list(actions_from_stream(lines, Call(), time.perf_counter()))


def test_an_error_frame_after_a_finish_reason_fails_closed() -> None:
    lines = [
        data_line({"choices": [{"delta": {"content": "done"}, "finish_reason": "stop"}]}),
        "",
        data_line({"error": {"code": 503, "message": "later"}}),
        "",
        "data: [DONE]",
        "",
    ]

    with pytest.raises(StreamFailure) as failure:
        list(actions_from_stream(lines, Call(), time.perf_counter()))

    assert failure.value.status_code == 503


def test_a_reply_without_a_finish_reason_finishes_its_last_line_on_done() -> None:
    lines = [
        data_line({"choices": [{"delta": {"content": "key cmd+n\npress #12"}}]}),
        "",
        "data: [DONE]",
        "",
    ]

    actions, call = run(lines)

    assert actions == ["key cmd+n", "press #12"]
    assert not call.cut


def test_a_reply_without_a_finish_reason_or_done_does_not_run_its_unfinished_line() -> None:
    lines = [data_line({"choices": [{"delta": {"content": "key cmd+n\npress #1"}}]}), ""]

    actions, call = run(lines)

    assert actions == ["key cmd+n"]
    assert call.cut and "unfinished line not run" in call.errors[-1]
