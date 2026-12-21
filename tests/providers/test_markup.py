from __future__ import annotations

import json

import httpx
import pytest

from runtime import model_options
from runtime.actions import MAX_LINE_LENGTH, LineStream, parse
from runtime.planner import ChatBrain
from runtime.taskends import NO_ACTION_REPLY
from tests.providers.test_anthropic_stream import brain_for as anthropic_brain_for
from tests.providers.test_anthropic_stream import sse as anthropic_sse
from tests.support.longtask_fakes import BoardSession, Planner

DONE = "data: [DONE]\n\n"
WRAPPERS = [
    "<tool_call>\npress #1\ndone\n</tool_call>\n",
    '<tool_calls>\n<function_call name="act">\nkey cmd+n\ndone\n</function_call>\n</tool_calls>\n',
    "<｜DSML｜function_calls>\n<｜DSML｜invoke name=\"act\">\n"
    "<｜DSML｜parameter name=\"lines\">press #1\ndone</｜DSML｜parameter>\n"
    "</｜DSML｜invoke>\n</｜DSML｜function_calls>\n",
    "<｜tool▁calls▁begin｜>\npress #1\n<｜tool▁call▁end｜>\ndone\n<｜tool▁calls▁end｜>\n",
    "<|tool_call|>\npress #1\ndone\n<|/tool_call|>\n",
    "＜｜DSML｜function_calls＞\npress #1\ndone\n＜/｜DSML｜function_calls＞\n",
    "<actions>\npress #1\ndone\n</actions>\n",
    '{"tool_calls": [{"name": "act", "arguments": {"lines": ["press #1"]}}]}\ndone\n',
    "DSML|function_calls\npress #1\ndone\nDSML|/function_calls\n",
]
MALFORMED = [
    "</tool_call>\ndone\n",
    '<tool_call name="act"\npress #1\ndone\n</tool_call>\n',
    "<tool_call\npress #1\ndone\n",
    "<tool_call\n>\npress #1\ndone\n</tool_call>\n",
    "< tool_call>\npress #1\ndone\n</tool_call>\n",
    'invoke name="act"\npress #1\ndone\n</invoke>\n',
    "tool_call>\npress #1\ndone\n",
]
TRUNCATED = [
    "<tool_call>\npress #1\ndone\n",
    "<｜DSML｜function_calls>\npress #1\ndone",
    "<|tool_call|>\npress #1\ndone\n",
]


def sse(content: str, finish_reason: str | None = None) -> str:
    choice: dict[str, object] = {"delta": {"content": content}}
    if finish_reason is not None:
        choice["finish_reason"] = finish_reason

    return "data: " + json.dumps({"choices": [choice]}) + "\n\n"


def sse_stream(*chunks: str) -> str:
    return "".join(sse(chunk) for chunk in chunks) + DONE


def feed(*chunks: str) -> tuple[list[str], list[str]]:
    stream = LineStream()
    actions = []
    for chunk in chunks:
        actions.extend(stream.feed(chunk))
    actions.extend(stream.finish())

    return [action.line() for action in actions], stream.errors


class Endpoint:
    def __init__(self, responses: list[httpx.Response]) -> None:
        self.responses = list(responses)
        self.bodies: list[dict[str, object]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        return self.responses.pop(0)


def brain_for(*responses: httpx.Response) -> tuple[ChatBrain, Endpoint]:
    endpoint = Endpoint(list(responses))
    brain = ChatBrain("openrouter", model="example/model", api_key="fake")
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(endpoint))
    brain.log_usage = False
    brain.reasoning_memory = model_options.ReasoningMemory()

    return brain, endpoint


@pytest.mark.parametrize("text", WRAPPERS)
def test_tool_wrappers_never_run_embedded_actions_or_done(text: str) -> None:
    actions, errors = feed(text)

    assert actions == []
    assert errors


def test_partial_chunks_cannot_release_actions_inside_a_wrapper() -> None:
    stream = LineStream()
    actions = []
    text = "<tool_call>\npress #1\ndone\n</tool_call>\n"

    for start in range(0, len(text), 3):
        actions.extend(stream.feed(text[start:start + 3]))
    actions.extend(stream.finish())

    assert actions == []
    assert stream.errors


def test_markup_after_valid_lines_blocks_later_actions_and_done() -> None:
    actions, errors = feed("press #1\n", "<tool_call>\n", "press #2\n", "done\n", "</tool_call>\n", "done\n")

    assert actions == ["press #1"]
    assert errors


@pytest.mark.parametrize("text", MALFORMED)
def test_plain_malformed_markup_does_not_become_actions_or_done(text: str) -> None:
    actions, errors = feed(text)

    assert actions == []
    assert errors


@pytest.mark.parametrize("text", TRUNCATED)
def test_truncated_markup_does_not_run_embedded_lines_or_done(text: str) -> None:
    actions, errors = feed(text)

    assert actions == []
    assert errors


def test_chat_stream_with_split_deltas_suppresses_markup_and_records_error() -> None:
    body = sse_stream("<tool_", "call>\npress #", "1\ndone\n</tool_", "call>\n")
    brain, _ = brain_for(httpx.Response(200, text=body))
    try:
        actions = [action.line() for action in brain.plan("en", "run", None, [], system="instructions")]
        errors = brain.last.errors
        is_cut = brain.last.cut
    finally:
        brain.http.close()

    assert actions == []
    assert errors and "markup" in errors[0]
    assert not is_cut


def test_anthropic_stream_with_split_text_deltas_suppresses_markup() -> None:
    body = anthropic_sse("<tool_", "call>\npress #1\n", "done\n</tool_", "call>\n")
    brain = anthropic_brain_for(body)
    try:
        actions = [action.line() for action in brain.plan("en", "run", None, [], system="instructions")]
        errors = brain.last.errors
        is_cut = brain.last.cut
    finally:
        brain.http.close()

    assert actions == []
    assert errors and "markup" in errors[0]
    assert not is_cut


def test_truncated_markup_keeps_the_single_retry_with_more_room() -> None:
    first = sse("<tool_call>\npress #1\ndone\n", "length") + DONE
    second = sse_stream("press #1\n", "done\n")
    brain, endpoint = brain_for(httpx.Response(200, text=first), httpx.Response(200, text=second))
    try:
        actions = [action.line() for action in brain.plan("en", "run", None, [], system="instructions")]
        errors = brain.last.errors
    finally:
        brain.http.close()

    assert actions == ["press #1", "done"]
    assert len(endpoint.bodies) == 2
    assert endpoint.bodies[0]["max_tokens"] < endpoint.bodies[1]["max_tokens"]
    assert endpoint.bodies[1]["max_tokens"] == model_options.MAX_TOKENS_WITH_REASONING
    assert errors == []


def test_malformed_markup_uses_the_existing_single_no_action_correction() -> None:
    planner = Planner(["<tool_call>\npress #1\ndone\n</tool_call>\n", "press #1\ndone"])
    session = BoardSession(planner)

    report = session.handle("press it", "en")

    assert session.ex.ran == ["press #1"]
    assert report.finished and len(planner.turns) == 2
    assert NO_ACTION_REPLY in planner.turns[1]["history"]


def test_an_overlong_markup_opener_blocks_embedded_actions() -> None:
    text = "<tool_call>" + "x" * (MAX_LINE_LENGTH + 1) + "\npress #1\ndone\n"
    stream = LineStream()

    actions = stream.feed(text) + stream.finish()

    assert parse(text) == []
    assert actions == []
    assert any("markup" in error for error in stream.errors)


def test_markup_after_an_overlong_prefix_still_taints_the_stream() -> None:
    text = "x" * (MAX_LINE_LENGTH + 1) + "<tool_call>\npress #1\ndone\n"
    stream = LineStream()
    actions = []

    for start in range(0, len(text), 4096):
        actions.extend(stream.feed(text[start:start + 4096]))
    actions.extend(stream.finish())

    assert parse(text) == []
    assert actions == []
    assert any("markup" in error for error in stream.errors)


def test_quoted_markup_inside_an_overlong_line_does_not_block_later_actions() -> None:
    line = 'type "' + "<tool_call>" + "x" * MAX_LINE_LENGTH + '"'
    text = line + "\ndone\n"
    stream = LineStream()

    actions = stream.feed(text) + stream.finish()

    assert [action.line() for action in parse(text)] == ["done"]
    assert [action.line() for action in actions] == ["done"]
    assert len(stream.errors) == 1


def test_quoted_markup_and_markdown_are_preserved() -> None:
    text = (
        'answer "Use **bold**, `code`, <tool_call> tags and <b>HTML</b>."\n'
        'type "DSML looks like <｜DSML｜function_calls> and <|tool_call|>"\n'
        'open_url "https://example.com/?q=<tool_call>" tab\n'
        'type "a\\n<tool_call>\\ndone"\n'
    )
    stream = LineStream()

    actions = stream.feed(text) + stream.finish()

    assert stream.errors == []
    assert [action.verb for action in actions] == ["answer", "type", "open_url", "type"]
    assert "**bold**" in actions[0].text and "<tool_call> tags" in actions[0].text
    assert "<｜DSML｜function_calls>" in actions[1].text and "<|tool_call|>" in actions[1].text
    assert actions[2].text == "https://example.com/?q=<tool_call>" and actions[2].opens_in_new_tab
    assert actions[3].text == r"a\n<tool_call>\ndone"


def test_markdown_bullets_fences_and_quoted_comparisons_still_parse() -> None:
    text = (
        '# a < b and tool_calls note\n'
        '// a < b note\n'
        '1. press #1\n'
        '- type "2 < 3 and 4 > 1"\n'
        'key a < b\n'
        '```text\nkey cmd+n\n```\ndone\n'
    )

    actions, errors = feed(text)

    assert errors == []
    assert actions == ["press #1", 'type "2 < 3 and 4 > 1"', "key a<b", "key cmd+n", "done"]
