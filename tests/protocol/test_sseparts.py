from __future__ import annotations

import json
import time

import pytest

from runtime.completions import (
    MAXIMUM_EVENT_CHARACTERS,
    MAXIMUM_REPLY_CHARACTERS,
    StreamFailure,
    actions_from_stream,
)
from runtime.planner import Call


def data_line(event: object) -> str:
    return "data: " + json.dumps(event)


def delta_event(content: object) -> dict[str, object]:
    return {"choices": [{"delta": {"content": content}}]}


def run(lines: list[str], call: Call | None = None) -> tuple[list[str], Call]:
    active_call = call if call is not None else Call()
    actions = [action.line() for action in actions_from_stream(lines, active_call, time.perf_counter())]
    return actions, active_call


class CountingLines:
    def __init__(self, lines: list[str]) -> None:
        self._lines = lines
        self.consumed = 0

    def __iter__(self) -> CountingLines:
        return self

    def __next__(self) -> str:
        if self.consumed >= len(self._lines):
            raise StopIteration
        line = self._lines[self.consumed]
        self.consumed += 1
        return line


def test_multi_data_field_json_is_read_until_the_blank_delimiter() -> None:
    lines = [
        'data: {"choices":[{"delta":',
        'data: {"content":"key cmd+n\\n"}}]}',
        "",
        "data: [DONE]",
        "",
    ]

    actions, call = run(lines)

    assert actions == ["key cmd+n"]
    assert call.text == "key cmd+n\n"
    assert not call.cut


def test_comments_and_other_fields_do_not_break_a_segmented_event() -> None:
    lines = [
        ": keepalive",
        'data: {"choices":[{"delta":',
        "event: message",
        ": another comment",
        'data: {"content":"done\\n"}}]}',
        "",
        "data: [DONE]",
    ]

    actions, call = run(lines)

    assert actions == ["done"]
    assert call.text == "done\n"


def test_already_complete_events_stream_immediately_without_blank_lines() -> None:
    lines = CountingLines([data_line(delta_event("key cmd+n\n")), "data: [DONE]"])
    stream = actions_from_stream(lines, Call(), time.perf_counter())

    first = next(stream)

    assert first.line() == "key cmd+n"
    assert lines.consumed == 1


def test_done_ends_the_stream_without_a_blank_line_and_ignores_later_events() -> None:
    lines = CountingLines([
        data_line(delta_event("done\n")),
        "data: [DONE]",
        data_line(delta_event("press #1\n")),
    ])
    call = Call()

    actions = [action.line() for action in actions_from_stream(lines, call, time.perf_counter())]

    assert actions == ["done"]
    assert lines.consumed == 2
    assert not call.cut


def test_content_array_parts_are_joined_in_order() -> None:
    content = [{"type": "text", "text": "key cmd+n\n"}, {"type": "text", "text": "done\n"}]
    lines = [data_line(delta_event(content)), "", "data: [DONE]", ""]

    actions, call = run(lines)

    assert actions == ["key cmd+n", "done"]
    assert call.text == "key cmd+n\ndone\n"


@pytest.mark.parametrize("content", [
    [{"type": "text", "text": "key cmd+n\n"}, {"type": "image_url", "text": "done\n"}],
    [{"type": "text", "text": "key cmd+n\n"}, {"type": "text", "text": 3}],
    [{"type": "text", "text": "key cmd+n\n"}, {"type": "text"}],
    [{"text": "key cmd+n\n"}],
    [None],
    3,
    {"type": "text", "text": "key cmd+n\n"},
])
def test_malformed_content_shapes_fail_closed_without_emitting_text(content: object) -> None:
    call = Call()
    lines = [data_line(delta_event(content)), "", "data: [DONE]", ""]

    with pytest.raises(StreamFailure):
        list(actions_from_stream(lines, call, time.perf_counter()))

    assert call.text == ""


@pytest.mark.parametrize("lines", [
    ['data: {"choices":[{"delta":', ""],
    ["data: not json"],
    ["data: []", ""],
    ['data: {"choices":[', "data: [DONE]"],
    ['data: {"choices":[]', "data: {\"usage\":{}}", ""],
])
def test_malformed_or_unterminated_events_fail_closed(lines: list[str]) -> None:
    with pytest.raises(StreamFailure):
        list(actions_from_stream(lines, Call(), time.perf_counter()))


@pytest.mark.parametrize("event, status", [
    ({"error": {"code": 429, "message": "secret"}}, 429),
    ({"error": "invalid_api_key"}, 401),
    ({"choices": [{"error": {"type": "rate_limit_exceeded"}}]}, 429),
    ({"choices": [{"delta": {"error": {"status_code": 503}}}]}, 503),
])
def test_error_shapes_keep_their_status_without_leaking_details(event: object, status: int) -> None:
    lines = [data_line(event), "", "data: [DONE]", ""]

    with pytest.raises(StreamFailure) as failure:
        list(actions_from_stream(lines, Call(), time.perf_counter()))

    assert failure.value.status_code == status
    assert str(failure.value) == "invalid completion stream"


@pytest.mark.parametrize("event", [
    {"choices": {}},
    {"choices": [{"delta": {}}, {"delta": {}}]},
    {"choices": [{}]},
    {"choices": ["not a choice"]},
    {"choices": [{"delta": "not a delta"}]},
    {"choices": [{"delta": {}, "finish_reason": 3}]},
])
def test_malformed_event_shapes_fail_closed(event: object) -> None:
    lines = [data_line(event), "", "data: [DONE]", ""]

    with pytest.raises(StreamFailure):
        list(actions_from_stream(lines, Call(), time.perf_counter()))


def test_usage_and_timing_metrics_survive_segmented_events() -> None:
    lines = [
        'data: {"choices":[{"delta":',
        'data: {"content":"key cmd+n\\n"}}]}',
        "",
        'data: {"usage":',
        'data: {"prompt_tokens":3,"completion_tokens":1}}',
        "",
        "data: [DONE]",
        "",
    ]

    actions, call = run(lines)

    assert actions == ["key cmd+n"]
    assert call.usage_reported and call.prompt_tokens == 3 and call.completion_tokens == 1
    assert call.ms_first_token is not None and call.ms_first_line is not None
    assert not call.cut


@pytest.mark.parametrize("lines", [
    ["data: " + "x" * (MAXIMUM_EVENT_CHARACTERS + 1), ""],
    ["data: " + "x" * (MAXIMUM_EVENT_CHARACTERS - 1), "data: xx", "", "data: [DONE]"],
])
def test_oversized_event_buffers_fail_closed(lines: list[str]) -> None:
    with pytest.raises(StreamFailure):
        list(actions_from_stream(lines, Call(), time.perf_counter()))


def test_total_accumulated_text_is_bounded_across_events() -> None:
    chunk = "a" * 1000
    lines = []
    for _ in range(MAXIMUM_REPLY_CHARACTERS // len(chunk) + 2):
        lines.extend([data_line(delta_event(chunk)), ""])
    lines.extend(["data: [DONE]", ""])
    call = Call()

    with pytest.raises(StreamFailure):
        list(actions_from_stream(lines, call, time.perf_counter()))

    assert len(call.text) <= MAXIMUM_REPLY_CHARACTERS


def test_splitting_json_inside_a_string_is_not_concatenated_unsafely() -> None:
    lines = [
        'data: {"choices":[{"delta":{"content":"key cmd',
        'data: +n\\n"}}]}',
        "",
        "data: [DONE]",
    ]

    with pytest.raises(StreamFailure):
        list(actions_from_stream(lines, Call(), time.perf_counter()))


def test_complete_line_followed_by_blank_delimiter_is_emitted_once() -> None:
    lines = [
        data_line(delta_event("key cmd+n\n")),
        "",
        data_line(delta_event("done\n")),
        "",
        "data: [DONE]",
        "",
    ]

    actions, call = run(lines)

    assert actions == ["key cmd+n", "done"]
    assert call.text == "key cmd+n\ndone\n"


def test_malformed_action_lines_are_recorded_but_not_emitted() -> None:
    lines = [data_line(delta_event("not_an_action\nkey cmd+n\n")), "", "data: [DONE]", ""]

    actions, call = run(lines)

    assert actions == ["key cmd+n"]
    assert call.errors
    assert call.text == "not_an_action\nkey cmd+n\n"


def test_truncated_reply_does_not_run_its_unfinished_line() -> None:
    lines = [
        data_line(delta_event("key cmd+n\npress #1")),
        "",
        data_line({"choices": [{"delta": {}, "finish_reason": "length"}]}),
        "",
        "data: [DONE]",
        "",
    ]

    actions, call = run(lines)

    assert actions == ["key cmd+n"]
    assert call.cut and "unfinished line not run" in call.errors[-1]


def test_an_unterminated_event_after_complete_events_does_not_finish_pending_text() -> None:
    lines = [
        data_line(delta_event("key cmd+n\npress #1")),
        'data: {"choices":[',
    ]
    call = Call()
    stream = actions_from_stream(lines, call, time.perf_counter())

    first = next(stream)
    with pytest.raises(StreamFailure):
        next(stream)

    assert first.line() == "key cmd+n"
    assert call.text == "key cmd+n\npress #1"


def test_blank_lines_comments_and_done_alone_emit_nothing() -> None:
    lines = ["", ": ping", "event: message", "", "data: [DONE]", ""]

    actions, call = run(lines)

    assert actions == []
    assert call.text == ""
    assert not call.cut
