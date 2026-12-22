from __future__ import annotations

import json
from collections.abc import Iterator

import httpx
import pytest

from runtime import model_options
from runtime.completions import CUT_REPLY
from runtime.conversation import Conversation
from runtime.errors import BrainError, Interrupted
from runtime.planner import system_prompt
from runtime.retrying import LINES_ONLY
from tests.providers.test_reasoning_retry import MODEL, PICTURE, STREAM, FakeEndpoint, a_brain

CUT_BEFORE_A_LINE = 'data: {"choices":[{"delta":{"content":""},"finish_reason":"length"}]}\n\ndata: [DONE]\n\n'
CUT_AFTER_A_LINE = ('data: {"choices":[{"delta":{"content":"press #1\\npress"}}]}\n\n'
                    'data: {"choices":[{"delta":{"content":""},"finish_reason":"length"}]}\n\ndata: [DONE]\n\n')
CUT_WITH_A_PARTIAL_LINE = ('data: {"choices":[{"delta":{"content":"press #1"}}]}\n\n'
                           'data: {"choices":[{"delta":{"content":""},"finish_reason":"length"}]}\n\n'
                           'data: [DONE]\n\n')
FILTERED_BEFORE_A_LINE = ('data: {"choices":[{"delta":{"content":""},"finish_reason":"content_filter"}]}\n\n'
                          'data: [DONE]\n\n')
FAILED_BEFORE_A_LINE = ('data: {"choices":[{"delta":{"content":""},"finish_reason":"error"}]}\n\n'
                        'data: [DONE]\n\n')
CLOSED_WITHOUT_A_MARKER = 'data: {"choices":[{"delta":{"content":""}}]}\n\n'
CUT_WITH_USAGE = ('data: {"choices":[{"delta":{"content":""}}],"usage":'
                  '{"prompt_tokens":10,"completion_tokens":1,"cost":0.01}}\n\n'
                  'data: {"choices":[{"delta":{"content":""},"finish_reason":"length"}]}\n\ndata: [DONE]\n\n')
STREAM_WITH_USAGE = ('data: {"choices":[{"delta":{"content":"done\\n"}}],"usage":'
                     '{"prompt_tokens":20,"completion_tokens":2,"cost":0.02}}\n\n'
                     'data: [DONE]\n\n')
CUT_MODEL = "example/cut-model"
REFUSAL_WITHOUT_REASONING = {"error": {"message": "some other refusal entirely"}}


def body_of(limited_reasoning: bool) -> dict[str, object]:
    endpoint = FakeEndpoint([httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint)
    brain.limited_reasoning = limited_reasoning
    list(brain.plan("en", "press ok", None, []))

    return endpoint.bodies[0]


def test_a_request_that_reasons_has_room_for_the_thought_and_the_reply() -> None:
    body = body_of(limited_reasoning=True)

    assert body["reasoning"] != model_options.DISABLED_REASONING
    assert body["max_tokens"] == model_options.MAX_TOKENS_WITH_REASONING


def test_a_request_that_does_not_reason_keeps_its_short_limit() -> None:
    body = body_of(limited_reasoning=False)

    assert body["reasoning"] == model_options.DISABLED_REASONING
    assert body["max_tokens"] < model_options.MAX_TOKENS_WITH_REASONING


def test_a_family_that_always_reasons_has_room_on_another_gateway() -> None:
    endpoint = FakeEndpoint([httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, "google/gemini-3.6-flash", provider="vercel")
    try:
        list(brain.plan("en", "press ok", None, []))
    finally:
        brain.http.close()

    body = endpoint.bodies[0]
    assert "reasoning" not in body
    assert body["max_tokens"] == model_options.MAX_TOKENS_WITH_REASONING


def test_a_request_that_reasons_has_room_on_another_gateway() -> None:
    endpoint = FakeEndpoint([httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, MODEL, provider="vercel")
    brain.limited_reasoning = True
    try:
        list(brain.plan("en", "press ok", None, []))
    finally:
        brain.http.close()

    assert endpoint.bodies[0]["max_tokens"] == model_options.MAX_TOKENS_WITH_REASONING


def test_a_reply_cut_before_any_line_is_retried_once_with_more_room() -> None:
    endpoint = FakeEndpoint([httpx.Response(200, text=CUT_BEFORE_A_LINE), httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, MODEL)

    lines = [action.line() for action in brain.plan("en", "press ok", None, [])]

    assert lines == ["done"]
    assert endpoint.bodies[0]["max_tokens"] < model_options.MAX_TOKENS_WITH_REASONING
    assert endpoint.bodies[1]["max_tokens"] == model_options.MAX_TOKENS_WITH_REASONING
    assert endpoint.bodies[1]["messages"] == endpoint.bodies[0]["messages"]


def test_a_refusal_that_arrives_as_a_stream_is_read_before_the_retry() -> None:
    refusal = iter([json.dumps({"error": {"message": "reasoning cannot be disabled"}}).encode()])
    endpoint = FakeEndpoint([httpx.Response(400, content=refusal), httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, MODEL)

    lines = [action.line() for action in brain.plan("en", "press ok", None, [])]

    assert lines == ["done"]


def test_a_reply_cut_again_after_the_retry_is_an_error_and_not_an_empty_plan() -> None:
    endpoint = FakeEndpoint([httpx.Response(200, text=CUT_BEFORE_A_LINE)] * 2)
    brain = a_brain(endpoint, MODEL)

    with pytest.raises(BrainError, match=CUT_REPLY):
        list(brain.plan("en", "press ok", None, []))

    assert len(endpoint.bodies) == 2


def test_a_cut_reply_retried_reaches_the_conversation_once_without_the_cut_text() -> None:
    endpoint = FakeEndpoint([httpx.Response(200, text=CUT_WITH_A_PARTIAL_LINE), httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, MODEL)
    exchange = Conversation(system_prompt())

    list(brain.plan("en", "press ok", None, [], conversation=exchange))

    assert [message["role"] for message in exchange.messages] == ["system", "user", "assistant"]
    assert exchange.messages[-1]["content"] == "done\n"


def test_a_reply_cut_after_a_whole_line_keeps_the_lines_it_gave() -> None:
    brain = a_brain(FakeEndpoint([httpx.Response(200, text=CUT_AFTER_A_LINE)]), MODEL)

    lines = [action.line() for action in brain.plan("en", "press ok", None, [])]

    assert lines == ["press #1"] and brain.last.cut


@pytest.mark.parametrize("text", [FILTERED_BEFORE_A_LINE, FAILED_BEFORE_A_LINE, CLOSED_WITHOUT_A_MARKER])
def test_a_reply_the_model_did_not_finish_running_out_of_room_is_not_retried(text: str) -> None:
    endpoint = FakeEndpoint([httpx.Response(200, text=text), httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, MODEL)

    with pytest.raises(BrainError, match=CUT_REPLY):
        list(brain.plan("en", "press ok", None, []))

    assert len(endpoint.bodies) == 1


def test_a_turn_that_already_had_the_reasoning_room_is_asked_once_for_the_lines_alone() -> None:
    endpoint = FakeEndpoint([httpx.Response(200, text=CUT_BEFORE_A_LINE), httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, MODEL)
    brain.limited_reasoning = True

    lines = [action.line() for action in brain.plan("en", "press ok", None, [])]

    first, second = (body["messages"] for body in endpoint.bodies)
    assert lines == ["done"]
    assert second == [*first, {"role": "user", "content": LINES_ONLY}]
    assert endpoint.bodies[1]["reasoning"] == model_options.DISABLED_REASONING
    assert endpoint.bodies[1]["max_tokens"] == model_options.MAX_TOKENS_WITH_REASONING


def test_a_refusal_fallback_never_reopens_the_room_retry() -> None:
    endpoint = FakeEndpoint([httpx.Response(200, text=CUT_BEFORE_A_LINE),
                             httpx.Response(400, json=REFUSAL_WITHOUT_REASONING),
                             httpx.Response(200, text=CUT_BEFORE_A_LINE),
                             httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, CUT_MODEL)

    with pytest.raises(BrainError, match=CUT_REPLY):
        list(brain.plan("en", "press ok", None, [], picture=PICTURE))

    assert len(endpoint.bodies) == 3


def test_a_retried_turn_charges_both_requests_to_the_call() -> None:
    endpoint = FakeEndpoint([httpx.Response(200, text=CUT_WITH_USAGE), httpx.Response(200, text=STREAM_WITH_USAGE)])
    brain = a_brain(endpoint, MODEL)

    assert [action.line() for action in brain.plan("en", "press ok", None, [])] == ["done"]

    assert len(endpoint.bodies) == 2
    assert brain.last.cost_usd == pytest.approx(0.03)
    assert brain.last.prompt_tokens == 30
    assert brain.last.completion_tokens == 3


def test_a_closed_retried_stream_keeps_the_action_it_gave_in_the_conversation() -> None:
    endpoint = FakeEndpoint([httpx.Response(200, text=CUT_BEFORE_A_LINE), httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, MODEL)
    exchange = Conversation(system_prompt())

    plan = brain.plan("en", "press ok", None, [], conversation=exchange)
    first = next(plan)
    plan.close()

    assert first.line() == "done"
    assert exchange.messages[-1] == {"role": "assistant", "content": "done"}


def test_a_stale_request_is_never_sent() -> None:
    endpoint = FakeEndpoint([httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, MODEL)

    def guard() -> None:
        raise Interrupted("The request changed")

    brain.guard = guard
    with pytest.raises(Interrupted):
        list(brain.plan("en", "press ok", None, []))

    assert endpoint.bodies == []


class CutStream(httpx.SyncByteStream):
    def __init__(self, text: str, closed: list[bool]) -> None:
        self.text, self.closed = text.encode(), closed

    def __iter__(self) -> Iterator[bytes]:
        yield self.text

    def close(self) -> None:
        self.closed.append(True)


class CutEndpoint:
    def __init__(self, closed: list[bool]) -> None:
        self.closed, self.bodies = closed, []

    def respond(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        return httpx.Response(200, stream=CutStream(CUT_BEFORE_A_LINE, self.closed))


def test_a_request_that_went_stale_is_never_resent_on_the_retry() -> None:
    closed: list[bool] = []
    endpoint = CutEndpoint(closed)
    brain = a_brain(endpoint, MODEL)

    def guard() -> None:
        if closed:
            raise Interrupted("The request changed")

    brain.guard = guard
    with pytest.raises(Interrupted):
        list(brain.plan("en", "press ok", None, []))

    assert len(endpoint.bodies) == 1

