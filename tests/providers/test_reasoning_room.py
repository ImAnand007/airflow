from __future__ import annotations

import httpx
import pytest

from runtime import model_options
from runtime.completions import CUT_REPLY
from runtime.conversation import Conversation
from runtime.errors import BrainError
from runtime.planner import system_prompt
from tests.providers.test_reasoning_retry import MODEL, STREAM, FakeEndpoint, a_brain

CUT_BEFORE_A_LINE = 'data: {"choices":[{"delta":{"content":""},"finish_reason":"length"}]}\n\ndata: [DONE]\n\n'
CUT_AFTER_A_LINE = ('data: {"choices":[{"delta":{"content":"press #1\\npress"}}]}\n\n'
                    'data: {"choices":[{"delta":{"content":""},"finish_reason":"length"}]}\n\ndata: [DONE]\n\n')
CUT_WITH_A_PARTIAL_LINE = ('data: {"choices":[{"delta":{"content":"press #1"}}]}\n\n'
                           'data: {"choices":[{"delta":{"content":""},"finish_reason":"length"}]}\n\n'
                           'data: [DONE]\n\n')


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
