from __future__ import annotations

import json

import httpx
import pytest

from runtime.conversation import Conversation
from runtime.errors import BrainError
from runtime.providers.anthropic import AnthropicBrain
from runtime.providers.base import Brain

PICTURE = "data:image/jpeg;base64,QUJD"
STREAM = (
    'event: message_start\ndata: {"type":"message_start","message":{"usage":{"input_tokens":5,'
    '"output_tokens":1}}}\n\n'
    'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,'
    '"delta":{"type":"text_delta","text":"done\\n"}}\n\n'
    'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"end_turn"},'
    '"usage":{"output_tokens":2}}\n\n'
    'event: message_stop\ndata: {"type":"message_stop"}\n\n'
)


def exchange(*, system: str | None = "instructions", picture: str | None = None,
             conversation=None) -> tuple[AnthropicBrain, httpx.Request]:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text=STREAM)

    brain = AnthropicBrain(api_key="test-key", http=httpx.Client(transport=httpx.MockTransport(handler)))
    brain.log_usage = False
    try:
        list(brain.plan("en", "run the private command", None, [], system=system, picture=picture,
                        conversation=conversation))
    finally:
        brain.http.close()

    assert len(requests) == 1
    return brain, requests[0]


def test_the_brain_satisfies_the_brain_protocol():
    brain = AnthropicBrain(api_key="test-key", http=httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, text=STREAM))))

    assert isinstance(brain, Brain) is True
    assert brain.cloud is True
    assert brain.provider == "anthropic"
    assert brain.model == "claude-opus-5-5"
    brain.http.close()


def test_the_request_is_a_streaming_call_to_the_messages_wire():
    brain, request = exchange()
    body = json.loads(request.content)

    assert request.method == "POST"
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["x-api-key"] == "test-key"
    assert request.headers["anthropic-version"] == "2026-10-21"
    assert request.headers["content-type"] == "application/json"
    assert body["model"] == brain.model
    assert body["stream"] is True
    assert body["max_tokens"] == 8000
    assert body["output_config"] == {"effort": "low"}


def test_the_body_carries_no_sampling_or_thinking_field():
    _, request = exchange()
    body = json.loads(request.content)
    sent = request.content.decode()

    for name in ("temperature", "top_p", "top_k", "thinking", "budget_tokens", "tool_choice", "tools"):
        assert name not in body
        assert name not in sent


def test_the_system_prompt_is_the_cached_prefix_before_every_message():
    _, request = exchange()
    body = json.loads(request.content)

    assert body["system"] == [{"type": "text", "text": "instructions",
                               "cache_control": {"type": "ephemeral"}}]
    assert body["messages"][0]["role"] == "user"
    assert "Command (the only user request): run the private command" in body["messages"][0]["content"]


def test_the_picture_is_a_base64_block_before_the_text():
    _, request = exchange(picture=PICTURE)
    body = json.loads(request.content)
    content = body["messages"][-1]["content"]

    assert content[0] == {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                      "data": "QUJD"}}
    assert content[1]["type"] == "text"
    assert "Command (the only user request): run the private command" in content[1]["text"]


def test_a_malformed_picture_is_refused():
    with pytest.raises(BrainError):
        exchange(picture="not-a-data-url")


def test_the_refusal_fallback_is_on_by_default():
    _, request = exchange()
    body = json.loads(request.content)

    assert body["fallbacks"] == "default"
    assert request.headers["anthropic-beta"] == "server-side-fallback-2026-07-01"


def test_an_exchange_puts_its_instructions_in_the_system_field():
    brain, request = exchange(system=None, conversation=Conversation("instructions", 16))
    body = json.loads(request.content)

    assert brain.last.has_picture is False
    assert body["system"] == [{"type": "text", "text": "instructions",
                               "cache_control": {"type": "ephemeral"}}]
    assert [message["role"] for message in body["messages"]] == ["user"]
    assert "Command (the only user request): run the private command" in body["messages"][0]["content"]


def test_a_non_200_status_is_a_brain_error_without_the_body():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text='{"error":{"message":"account details"}}')

    brain = AnthropicBrain(api_key="test-key", http=httpx.Client(transport=httpx.MockTransport(handler)))
    brain.log_usage = False
    try:
        with pytest.raises(BrainError) as raised:
            list(brain.plan("en", "run", None, [], system="instructions"))
    finally:
        brain.http.close()

    assert str(raised.value) == "anthropic HTTP 429"
    assert raised.value.status_code == 429
    assert "account details" not in str(raised.value)
