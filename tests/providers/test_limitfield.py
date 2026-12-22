from __future__ import annotations

import json

import httpx
import pytest

from runtime import model_options
from runtime.judge.client import ChatEndpoint, chat_completer
from runtime.providers import reading, registry
from tests.providers.test_reasoning_retry import STREAM, FakeEndpoint, a_brain
from tests.providers.test_reasoning_room import CUT_BEFORE_A_LINE
from tests.providers.test_registry import GOOD_ENTRY

REPLACED = "max_completion_tokens"
CHAT_VENDORS = tuple(vendor.name for vendor in registry.vendors() if vendor.wire == "chat")
PLAIN_VENDORS = tuple(name for name in CHAT_VENDORS if name != "openai")


def request_to(provider: str, model: str = "test-model") -> dict[str, object]:
    return model_options.chat_body(model_options.ChatRequest(
        provider=provider, model=model, messages=[], temperature=0.0, max_tokens=700,
        limited_reasoning=False, is_latency_routed=False))


@pytest.mark.parametrize("model", ["gpt-6", "gpt-6.2-mini", "gpt-6.3-astra", "o5", "gpt-4o"])
def test_the_openai_account_is_told_the_limit_in_the_field_its_reasoning_models_accept(model: str) -> None:
    body = request_to("openai", model)

    assert body[REPLACED] >= 700
    assert "max_tokens" not in body


@pytest.mark.parametrize("provider", PLAIN_VENDORS)
def test_every_other_chat_vendor_keeps_its_field(provider: str) -> None:
    body = request_to(provider)

    assert body["max_tokens"] == 700
    assert REPLACED not in body


def test_a_cut_openai_reply_is_still_given_more_room_once() -> None:
    endpoint = FakeEndpoint([httpx.Response(200, text=CUT_BEFORE_A_LINE), httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, "gpt-6", provider="openai")
    try:
        lines = [action.line() for action in brain.plan("en", "press ok", None, [])]
    finally:
        brain.http.close()

    assert lines == ["done"]
    assert [body[REPLACED] for body in endpoint.bodies] == [700, model_options.MAX_TOKENS_WITH_REASONING]


def test_the_judge_tells_the_openai_account_the_limit_in_the_same_field() -> None:
    bodies: list[dict[str, object]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        chat_completer(ChatEndpoint("openai", "https://api.example/v1", "gpt-6"), http)([], 120, 1.0)

    assert bodies[0][REPLACED] == 120
    assert "max_tokens" not in bodies[0]


def test_an_unknown_limit_field_is_refused() -> None:
    with pytest.raises(ValueError, match="limit field"):
        reading.parse({"providers": {"example": GOOD_ENTRY | {"limit_field": "tokens"}}, "quirks": {}})
