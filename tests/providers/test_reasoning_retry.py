from __future__ import annotations

import json

import httpx
import pytest

from runtime import model_options
from runtime.conversation import Conversation
from runtime.errors import BrainError
from runtime.planner import ChatBrain, system_prompt
from runtime.refusals import MAXIMUM_REFUSAL_CHARACTERS

MODEL = "example/plain-model"
PICTURE = "data:image/jpeg;base64,AAAA"
STREAM = 'data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\ndata: [DONE]\n\n'
REFUSAL = {"error": {"message": "Reasoning is mandatory for this endpoint and cannot be disabled."}}


@pytest.fixture(autouse=True)
def clear_look_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AIRFLOW_LOOK_MODEL", raising=False)


class FakeEndpoint:
    def __init__(self, responses: list[httpx.Response]) -> None:
        self.responses = responses
        self.bodies: list[dict[str, object]] = []

    def respond(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))

        return self.responses.pop(0)


def a_brain(endpoint: FakeEndpoint, model: str = MODEL, provider: str = "openrouter") -> ChatBrain:
    brain = ChatBrain(provider, model=model, api_key="fake")
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(endpoint.respond))
    brain.log_usage = False
    brain.reasoning_memory = model_options.ReasoningMemory()

    return brain


def refusals(count: int, body: object = REFUSAL) -> list[httpx.Response]:
    return [httpx.Response(400, json=body) for _ in range(count)]


def test_a_model_that_requires_reasoning_is_retried_once_with_low_effort() -> None:
    endpoint = FakeEndpoint([httpx.Response(400, json=REFUSAL), httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint)
    try:
        actions = list(brain.plan("en", "press Red", None, []))
    finally:
        brain.http.close()

    assert [action.line() for action in actions] == ["done"]
    assert [body["reasoning"] for body in endpoint.bodies] == [{"enabled": False}, {"effort": "low"}]
    assert endpoint.bodies[1]["model"] == endpoint.bodies[0]["model"]
    assert endpoint.bodies[1]["messages"] == endpoint.bodies[0]["messages"]


def test_the_model_is_remembered_so_the_next_turn_pays_no_failed_call() -> None:
    endpoint = FakeEndpoint([httpx.Response(400, json=REFUSAL), httpx.Response(200, text=STREAM),
                             httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint)
    try:
        list(brain.plan("en", "press Red", None, []))
        list(brain.plan("en", "press Blue", None, []))
    finally:
        brain.http.close()

    assert [body["reasoning"] for body in endpoint.bodies] == [
        {"enabled": False}, {"effort": "low"}, {"effort": "low"}]
    assert brain.reasoning_memory.rejects("openrouter", MODEL)


def test_a_second_refusal_raises_the_first_error_and_stops_after_two_attempts() -> None:
    second = {"error": {"message": "some other refusal entirely"}}
    endpoint = FakeEndpoint([httpx.Response(400, json=REFUSAL), httpx.Response(400, json=second)])
    brain = a_brain(endpoint)
    try:
        with pytest.raises(BrainError) as raised:
            list(brain.plan("en", "press Red", None, []))
    finally:
        brain.http.close()

    assert len(endpoint.bodies) == 2
    assert raised.value.status_code == 400
    assert "Reasoning is mandatory" in str(raised.value)
    assert "some other refusal" not in str(raised.value)
    assert not brain.reasoning_memory.rejects("openrouter", MODEL)


def test_a_request_that_kept_reasoning_is_never_retried() -> None:
    endpoint = FakeEndpoint([httpx.Response(400, json=REFUSAL)])
    brain = a_brain(endpoint, model="anthropic/claude-sonnet-5")
    try:
        with pytest.raises(BrainError):
            list(brain.plan("en", "press Red", None, []))
    finally:
        brain.http.close()

    assert len(endpoint.bodies) == 1
    assert endpoint.bodies[0]["reasoning"] == {"effort": "low"}


def test_a_provider_that_sends_no_reasoning_block_is_never_retried() -> None:
    endpoint = FakeEndpoint([httpx.Response(400, json=REFUSAL)])
    brain = a_brain(endpoint, model="openai/gpt-6.1-terra", provider="vercel")
    try:
        with pytest.raises(BrainError):
            list(brain.plan("en", "press Red", None, []))
    finally:
        brain.http.close()

    assert len(endpoint.bodies) == 1
    assert "reasoning" not in endpoint.bodies[0]


def test_a_picture_refusal_after_the_reasoning_retry_drops_the_picture_once() -> None:
    second = {"error": {"message": "some other refusal entirely"}}
    endpoint = FakeEndpoint([httpx.Response(400, json=REFUSAL), httpx.Response(400, json=second),
                             httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint)
    try:
        list(brain.plan("en", "look", None, [], picture=PICTURE))
    finally:
        brain.http.close()

    assert [body["reasoning"] for body in endpoint.bodies] == [
        {"enabled": False}, {"effort": "low"}, {"effort": "low"}]
    assert isinstance(endpoint.bodies[0]["messages"][-1]["content"], list)
    assert isinstance(endpoint.bodies[1]["messages"][-1]["content"], list)
    assert isinstance(endpoint.bodies[2]["messages"][-1]["content"], str)
    assert brain.last.has_picture is False and brain.last.picture_omitted is True
    assert not model_options.supports_picture("openrouter", MODEL)


def test_a_model_this_session_learned_asks_for_low_effort_at_once() -> None:
    endpoint = FakeEndpoint([httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint)
    brain.reasoning_memory.remember("openrouter", MODEL)
    try:
        list(brain.plan("en", "press Red", None, []))
    finally:
        brain.http.close()

    assert len(endpoint.bodies) == 1
    assert endpoint.bodies[0]["reasoning"] == {"effort": "low"}


def test_a_retried_turn_reaches_the_conversation_once() -> None:
    endpoint = FakeEndpoint([httpx.Response(400, json=REFUSAL), httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint)
    exchange = Conversation(system_prompt())
    try:
        list(brain.plan("en", "press Red", None, [], conversation=exchange))
    finally:
        brain.http.close()

    assert [message["role"] for message in exchange.messages] == ["system", "user", "assistant"]
    assert exchange.messages[-1]["content"] == "done\n"


def test_the_refusal_carries_the_vendors_own_message() -> None:
    message = "Reasoning is mandatory for this endpoint and cannot be disabled."
    endpoint = FakeEndpoint(refusals(2, {"error": {"message": message}}))
    brain = a_brain(endpoint)
    try:
        with pytest.raises(BrainError) as raised:
            list(brain.plan("en", "press Red", None, []))
    finally:
        brain.http.close()

    assert str(raised.value) == f"openrouter HTTP 400: {message}"


def test_a_long_or_markup_refusal_message_is_cut_and_escaped() -> None:
    endpoint = FakeEndpoint(refusals(2, {"error": {"message": "<" + "a" * 500}}))
    brain = a_brain(endpoint)
    try:
        with pytest.raises(BrainError) as raised:
            list(brain.plan("en", "press Red", None, []))
    finally:
        brain.http.close()

    assert str(raised.value) == "openrouter HTTP 400: &lt;" + "a" * (MAXIMUM_REFUSAL_CHARACTERS - 1)


@pytest.mark.parametrize("body", [{}, {"error": "images"}, {"error": {"message": "   "}}])
def test_a_refusal_without_a_usable_message_keeps_the_status_alone(body: object) -> None:
    endpoint = FakeEndpoint(refusals(2, body))
    brain = a_brain(endpoint)
    try:
        with pytest.raises(BrainError) as raised:
            list(brain.plan("en", "press Red", None, []))
    finally:
        brain.http.close()

    assert len(endpoint.bodies) == 2
    assert str(raised.value) == "openrouter HTTP 400"


def test_the_memory_is_bounded_and_keyed_by_provider_and_model() -> None:
    memory = model_options.ReasoningMemory(capacity=2)
    memory.remember("openrouter", "first")
    memory.remember("openrouter", "second:nitro")
    memory.remember("vercel", "third")

    assert memory.rejects("openrouter", "second")
    assert memory.rejects("vercel", "third")
    assert not memory.rejects("openrouter", "first")
    assert not memory.rejects("openrouter", "third")


def test_a_brain_keeps_the_process_wide_memory_by_default() -> None:
    assert ChatBrain.reasoning_memory is model_options.REASONING_MEMORY


@pytest.mark.parametrize(("status_code", "body", "expected"), [
    (400, {"reasoning": {"enabled": False}}, True),
    (400, {"reasoning": {"effort": "low"}}, False),
    (400, {"reasoning": {"enabled": True}}, False),
    (400, {}, False),
    (500, {"reasoning": {"enabled": False}}, False),
])
def test_only_a_refused_request_that_disabled_reasoning_is_retryable(
    status_code: int, body: dict[str, object], expected: bool,
) -> None:
    assert model_options.is_reasoning_refusal(status_code, body) is expected
