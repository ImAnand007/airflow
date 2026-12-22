"""The stable prefix of a planner round: the system block is marked cacheable where the vendor
needs to be told, driven by the quirks table and never by a model name in code.

Fakes only: an httpx MockTransport stands in for the network (AGENTS.md rules 1 and 2).
"""
from __future__ import annotations

import json

import httpx
import pytest

from runtime import model_options
from runtime.planner import PROVIDERS, ChatBrain, system_prompt

STREAM = 'data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\ndata: [DONE]\n\n'


def plan_once(provider: str, model: str, *, base_url: str | None = None,
              usage: dict[str, object] | None = None) -> tuple[ChatBrain, list[dict[str, object]]]:
    bodies: list[dict[str, object]] = []
    events = [{"choices": [{"delta": {"content": "done\n"}}]}]
    if usage is not None:
        events.append({"choices": [], "usage": usage})
    lines = ["data: " + json.dumps(event) for event in events] + ["data: [DONE]"]
    body = "\n\n".join(lines) + "\n\n"

    def respond(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))

        return httpx.Response(200, text=body)

    api_key = None if provider == "local" else "fake"
    brain = ChatBrain(provider, model=model, base_url=base_url, api_key=api_key)
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(respond))
    brain.log_usage = False
    try:
        list(brain.plan("en", "press Red", None, []))
    finally:
        brain.http.close()

    return brain, bodies


def test_a_claude_model_on_openrouter_marks_the_system_block_cacheable() -> None:
    _, bodies = plan_once("openrouter", "anthropic/claude-sonnet-5")

    system = bodies[0]["messages"][0]
    assert system["role"] == "system"
    assert system["content"] == [{"type": "text", "text": system_prompt(),
                                  "cache_control": {"type": "ephemeral"}}]


def test_the_cached_block_carries_the_whole_system_text() -> None:
    _, bodies = plan_once("openrouter", "anthropic/claude-opus-5.5:nitro")

    block = bodies[0]["messages"][0]["content"][0]
    assert block["text"] == system_prompt()


def test_a_non_claude_model_keeps_the_system_block_a_plain_string() -> None:
    _, bodies = plan_once("openrouter", "google/gemini-3.5-flash")

    assert bodies[0]["messages"][0] == {"role": "system", "content": system_prompt()}


def test_a_claude_model_on_another_gateway_keeps_the_plain_string() -> None:
    _, bodies = plan_once("vercel", "anthropic/claude-sonnet-5")

    assert bodies[0]["messages"][0] == {"role": "system", "content": system_prompt()}


def test_a_local_claude_model_keeps_the_plain_string() -> None:
    _, bodies = plan_once("vllm", "claude-local")

    assert bodies[0]["messages"][0] == {"role": "system", "content": system_prompt()}


@pytest.mark.parametrize("model", ["openai/gpt-6-luna", "openai/gpt-6.2-sol", "openai/gpt-6.3-astra"])
def test_a_family_that_caches_by_itself_writes_only_the_instructions_of_a_single_message(model: str) -> None:
    _, bodies = plan_once("openrouter", model)

    assert bodies[0]["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert isinstance(bodies[0]["messages"][1]["content"], str)
    assert bodies[0]["prompt_cache_options"] == {"mode": "explicit"}


def test_an_exchange_that_grows_keeps_the_cache_of_its_vendor() -> None:
    messages = [{"role": "system", "content": "rules"}, {"role": "user", "content": "one"},
                {"role": "assistant", "content": "wait"}, {"role": "user", "content": "two"}]
    request = model_options.ChatRequest("openrouter", "openai/gpt-6.3-astra", messages, 0.0, 700, False, False)

    assert "prompt_cache_options" not in model_options.chat_body(request)


@pytest.mark.parametrize(("provider", "model"), [
    ("openrouter", "anthropic/claude-sonnet-5"), ("openrouter", PROVIDERS["openrouter"]["model"]),
    ("openai", "gpt-6.3-astra"),
])
def test_no_other_request_carries_the_cache_options_of_that_family(provider: str, model: str) -> None:
    _, bodies = plan_once(provider, model)

    assert "prompt_cache_options" not in bodies[0]


def test_a_non_system_first_message_is_left_alone() -> None:
    messages = [{"role": "user", "content": "hola"}]

    assert model_options.cacheable_system(messages) == messages


def test_cached_tokens_are_reported_from_the_usage_details() -> None:
    usage = {"prompt_tokens": 120, "completion_tokens": 3,
             "prompt_tokens_details": {"cached_tokens": 100}}
    brain, _ = plan_once("openrouter", "anthropic/claude-sonnet-5", usage=usage)

    assert brain.last.prompt_tokens == 120 and brain.last.cached_tokens == 100


def test_the_default_openrouter_model_is_not_a_claude() -> None:
    assert not model_options.caches_system("openrouter", PROVIDERS["openrouter"]["model"])


@pytest.mark.parametrize(("provider", "model", "expected"), [
    ("openrouter", "anthropic/claude-sonnet-5", True),
    ("openrouter", "claude-opus-5-5", True),
    ("openrouter", "google/gemini-3.5-flash", False),
    ("vercel", "anthropic/claude-sonnet-5", False),
    ("local", "claude-local", False),
])
def test_the_cache_quirk_is_read_from_the_table(provider: str, model: str, expected: bool) -> None:
    assert model_options.caches_system(provider, model) is expected
