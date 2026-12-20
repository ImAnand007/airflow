from __future__ import annotations

import json

import httpx

from runtime.judge.client import ChatEndpoint, chat_completer
from runtime.judge.structured import MAXIMUM_REPLY_TOKENS
from runtime.model_options import DISABLED_REASONING, MAX_TOKENS_WITH_REASONING

BASE_URL = "https://example.test/v1"
MESSAGES = [{"role": "system", "content": "answer"}]
TEMPERATURE_REJECTING_MODEL = "anthropic/claude-opus-5-5"
REASONING_ONLY_MODEL = "google/gemini-3.6-flash"
PLAIN_MODEL = "deepseek/deepseek-v4.1-flash-1214"
LOW_EFFORT = {"effort": "low"}


def _body(provider: str, model: str, max_tokens: int = MAXIMUM_REPLY_TOKENS) -> dict:
    captured: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"},
                                                     "finish_reason": "stop"}]})

    endpoint = ChatEndpoint(provider=provider, base_url=BASE_URL, model=model, api_key="secret")
    chat_completer(endpoint, httpx.Client(transport=httpx.MockTransport(respond)))(MESSAGES, max_tokens, 1.0)

    return json.loads(captured[0].content)


def test_a_family_that_rejects_temperature_is_sent_without_it() -> None:
    body = _body("openrouter", TEMPERATURE_REJECTING_MODEL)

    assert "temperature" not in body


def test_a_family_that_accepts_temperature_keeps_the_cold_setting() -> None:
    body = _body("openrouter", PLAIN_MODEL)

    assert body["temperature"] == 0.0


def test_a_family_that_rejects_disabled_reasoning_gets_a_low_effort_and_room_for_it() -> None:
    body = _body("openrouter", TEMPERATURE_REJECTING_MODEL)

    assert body["reasoning"] == LOW_EFFORT
    assert body["max_tokens"] == MAX_TOKENS_WITH_REASONING


def test_a_reasoning_family_that_accepts_temperature_keeps_it_with_its_effort() -> None:
    body = _body("openrouter", REASONING_ONLY_MODEL)

    assert body["temperature"] == 0.0
    assert body["reasoning"] == LOW_EFFORT
    assert body["max_tokens"] == MAX_TOKENS_WITH_REASONING


def test_a_model_that_does_not_reason_keeps_the_judge_small_limit() -> None:
    body = _body("openrouter", PLAIN_MODEL)

    assert body["reasoning"] == DISABLED_REASONING
    assert body["max_tokens"] == MAXIMUM_REPLY_TOKENS


def test_a_vendor_outside_openrouter_is_sent_no_reasoning_field() -> None:
    body = _body("groq", "fast-judge")

    assert "reasoning" not in body
    assert body["max_tokens"] == MAXIMUM_REPLY_TOKENS


def test_the_judge_body_stays_non_streaming_for_openrouter() -> None:
    body = _body("openrouter", PLAIN_MODEL)

    assert body["stream"] is False
    assert "stream_options" not in body
    assert "usage" not in body
