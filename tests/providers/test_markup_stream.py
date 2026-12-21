from __future__ import annotations

import httpx
import pytest

from runtime.actions import MAX_LINE_LENGTH, LineStream, parse
from tests.providers.test_anthropic_stream import brain_for as anthropic_brain_for
from tests.providers.test_anthropic_stream import sse as anthropic_sse
from tests.providers.test_markup import brain_for, feed, sse_stream

QUOTED_ACTIONS = (
    'answer "Use <tool_call> tags and <b>HTML</b>."\n'
    'open_url "https://example.com/?q=<tool_call>" tab\n'
    'type "DSML <|tool_call|> and \\"quote\\""\ndone\n'
)


@pytest.mark.parametrize("chunk_size", [0, 1, 3, 7])
def test_split_stream_formats_preserve_quoted_arguments_with_markup(chunk_size: int) -> None:
    chunks = [QUOTED_ACTIONS] if chunk_size == 0 else [
        QUOTED_ACTIONS[index:index + chunk_size]
        for index in range(0, len(QUOTED_ACTIONS), chunk_size)
    ]

    actions, errors = feed(*chunks)

    assert errors == []
    assert actions == [action.line() for action in parse(QUOTED_ACTIONS)]


def test_split_chat_planner_stream_preserves_a_quoted_argument_with_markup() -> None:
    body = sse_stream('type "Use <tool_', 'call> literally"\n', "done\n")
    brain, _ = brain_for(httpx.Response(200, text=body))
    try:
        actions = [action.line() for action in brain.plan("en", "run", None, [], system="instructions")]
        errors = brain.last.errors
    finally:
        brain.http.close()

    assert actions == ['type "Use <tool_call> literally"', "done"]
    assert errors == []


def test_split_anthropic_planner_stream_preserves_a_quoted_argument_with_markup() -> None:
    body = anthropic_sse('type "Use <tool_', 'call> literally"\n', "done\n")
    brain = anthropic_brain_for(body)
    try:
        actions = [action.line() for action in brain.plan("en", "run", None, [], system="instructions")]
        errors = brain.last.errors
    finally:
        brain.http.close()

    assert actions == ['type "Use <tool_call> literally"', "done"]
    assert errors == []


def test_unclosed_quote_cannot_hide_markup_and_later_actions() -> None:
    text = 'type " <tool_call>\npress #1\ndone\n'

    actions, errors = feed(text)

    assert parse(text) == []
    assert actions == []
    assert errors


def test_unclosed_quote_in_an_overlong_line_cannot_hide_markup() -> None:
    text = 'type "' + "x" * MAX_LINE_LENGTH + " <tool_call>\ndone\n"
    stream = LineStream()
    actions = []

    for start in range(0, len(text), 4096):
        actions.extend(stream.feed(text[start:start + 4096]))
    actions.extend(stream.finish())

    assert actions == []
    assert any("markup" in error for error in stream.errors)
