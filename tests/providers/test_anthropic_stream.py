from __future__ import annotations

import json

import httpx
import pytest

from runtime.conversation import Conversation
from runtime.errors import BrainError
from runtime.providers.anthropic import AnthropicBrain

START_USAGE = ('{"input_tokens":100,"cache_creation_input_tokens":10,'
               '"cache_read_input_tokens":40,"output_tokens":1}')


def sse(*chunks: str, stop_reason: str = "end_turn") -> str:
    events = ['event: message_start\ndata: {"type":"message_start","message":{"usage":' + START_USAGE + "}}\n\n",
              'event: ping\ndata: {"type":"ping"}\n\n']
    for chunk in chunks:
        events.append('event: content_block_delta\ndata: {"type":"content_block_delta","index":0,'
                      '"delta":{"type":"thinking_delta","thinking":"hmm"}}\n\n')
        events.append('event: content_block_delta\ndata: {"type":"content_block_delta","index":0,'
                      '"delta":{"type":"text_delta","text":' + json.dumps(chunk) + "}}\n\n")
    events.append('event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":'
                  + json.dumps(stop_reason) + '},"usage":{"output_tokens":25}}\n\n')
    events.append('event: message_stop\ndata: {"type":"message_stop"}\n\n')

    return "".join(events)


def brain_for(response_text: str) -> AnthropicBrain:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=response_text)

    brain = AnthropicBrain(api_key="test-key", http=httpx.Client(transport=httpx.MockTransport(handler)))
    brain.log_usage = False

    return brain


def planned(response_text: str) -> tuple[AnthropicBrain, list[str]]:
    brain = brain_for(response_text)
    try:
        actions = [action.line() for action in brain.plan("en", "run", None, [], system="instructions")]
    finally:
        brain.http.close()

    return brain, actions


def test_each_line_is_yielded_as_soon_as_it_completes():
    brain = brain_for(sse("done\n", "press #2\n"))
    generator = brain.plan("en", "run", None, [], system="instructions")

    first = next(generator)

    assert first.line() == "done"
    assert brain.last.text == "done\n"
    assert brain.last.ms_first_token is not None
    assert brain.last.ms_first_line is not None
    assert [action.line() for action in generator] == ["press #2"]
    assert brain.last.cut is False
    generator.close()
    brain.http.close()


def test_cached_and_created_input_tokens_are_reported_separately():
    brain, actions = planned(sse("done\n"))

    assert actions == ["done"]
    assert brain.last.usage_reported is True
    assert brain.last.prompt_tokens == 150
    assert brain.last.cached_tokens == 40
    assert brain.last.completion_tokens == 25


def test_a_refusal_raises_after_the_text_it_already_yielded():
    brain = brain_for(sse("done\n", stop_reason="refusal"))
    generator = brain.plan("en", "run", None, [], system="instructions")

    assert next(generator).line() == "done"

    with pytest.raises(BrainError) as raised:
        next(generator)
    assert str(raised.value) == "anthropic refused the request"
    assert brain.last.completion_tokens == 25
    brain.http.close()


def test_a_reply_cut_at_max_tokens_does_not_run_its_unfinished_line():
    brain, actions = planned(sse("done\npress #2", stop_reason="max_tokens"))

    assert actions == ["done"]
    assert brain.last.cut is True
    assert "unfinished line not run" in brain.last.errors


def test_a_stream_that_ends_without_a_stop_reason_is_cut():
    text = 'event: message_start\ndata: {"type":"message_start","message":{"usage":' + START_USAGE + "}}\n\n"
    text += ('event: content_block_delta\ndata: {"type":"content_block_delta","index":0,'
             '"delta":{"type":"text_delta","text":"done\\npress #2"}}\n\n')
    brain, actions = planned(text)

    assert actions == ["done"]
    assert brain.last.cut is True


def test_a_stopped_reply_keeps_only_the_lines_that_ran():
    conversation = Conversation("instructions", 16)
    brain = brain_for(sse("done\n", "press #2"))
    generator = brain.plan("en", "run", None, [], conversation=conversation)

    assert next(generator).line() == "done"

    generator.close()

    assert conversation.messages[-1] == {"role": "assistant", "content": "done"}
    brain.http.close()


def test_an_error_event_stops_the_plan():
    with pytest.raises(BrainError) as raised:
        planned('event: error\ndata: {"type":"error","error":{"type":"overloaded_error"}}\n\n')

    assert str(raised.value) == "anthropic failed"


def test_a_malformed_event_stops_the_plan():
    with pytest.raises(BrainError) as raised:
        planned("event: content_block_delta\ndata: not json\n\n")

    assert str(raised.value) == "anthropic stream failed"
