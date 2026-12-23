from __future__ import annotations

import json

import httpx
import pytest

from runtime.planner import PROVIDERS, ChatBrain

from tests.support.template_server import does_not_know_templates

DEFAULT_OPENROUTER_MODEL = PROVIDERS["openrouter"]["model"]
ROUTED_FIELDS = ("model", "provider", "service_tier")

STREAM = (
    'data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\n'
    'data: {"usage":{"prompt_tokens":3,"completion_tokens":1,"cost":"0.0002"}}\n\n'
    "data: [DONE]\n\n"
)


def exchange(provider: str = "openrouter", *, routing: str = "", model: str | None = None,
             base_url: str | None = None, escalate: str | None = None, route: str = "") -> tuple[ChatBrain, httpx.Request]:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        unknown = does_not_know_templates(request)
        if unknown is not None:
            return unknown
        requests.append(request)
        return httpx.Response(200, text=STREAM)

    api_key = None if provider == "local" else "test-key"
    brain = ChatBrain(provider=provider, model=model or PROVIDERS[provider]["model"], base_url=base_url,
                      api_key=api_key, routing=routing)
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(handler))
    brain.log_usage = False
    brain.route = route
    if escalate is not None:
        brain.escalate(escalate)

    try:
        list(brain.plan("en", "run", None, [], system="instructions"))
    finally:
        brain.http.close()

    assert len(requests) == 1
    return brain, requests[0]


def test_default_openrouter_request_keeps_nitro_and_does_not_set_provider_routing() -> None:
    brain, request = exchange(routing="")
    body = json.loads(request.content)

    assert DEFAULT_OPENROUTER_MODEL.endswith(":nitro")
    assert body["model"] == DEFAULT_OPENROUTER_MODEL
    assert "provider" not in body and "service_tier" not in body
    assert brain.last.provider == "openrouter" and brain.last.model == DEFAULT_OPENROUTER_MODEL


@pytest.mark.parametrize("model", [DEFAULT_OPENROUTER_MODEL, "openai/gpt-6.3-astra"])
def test_latency_routing_asks_for_the_fast_tier_of_the_vendor(model: str) -> None:
    _, request = exchange(routing="latency", model=model)

    assert json.loads(request.content)["service_tier"] == "priority"


def test_latency_routing_sorts_by_latency_and_strips_nitro_only_on_the_wire() -> None:
    default_brain, default_request = exchange(routing="")
    latency_brain, latency_request = exchange(routing="latency")
    default_body = json.loads(default_request.content)
    latency_body = json.loads(latency_request.content)
    default_options = {key: value for key, value in default_body.items() if key not in ROUTED_FIELDS}
    latency_options = {key: value for key, value in latency_body.items() if key not in ROUTED_FIELDS}

    assert latency_body["model"] == DEFAULT_OPENROUTER_MODEL.removesuffix(":nitro")
    assert latency_body["provider"] == {"sort": "latency"}
    assert latency_options == default_options
    assert latency_brain.last.provider == "openrouter"
    assert latency_brain.last.model == DEFAULT_OPENROUTER_MODEL
    assert default_brain.last.model == DEFAULT_OPENROUTER_MODEL


def test_latency_routing_preserves_usage_and_limits() -> None:
    brain, request = exchange(routing="latency")
    body = json.loads(request.content)

    assert body["usage"] == {"include": True}
    assert body["max_tokens"] == brain.max_tokens
    assert brain.last.usage_reported
    assert (brain.last.prompt_tokens, brain.last.completion_tokens, brain.last.cost_usd) == (3, 1, 0.0002)


@pytest.mark.parametrize("model", ["deepseek/deepseek-v4-pro", "deepseek/example:nitro:floor"])
def test_latency_routing_leaves_other_model_names_unchanged(model: str) -> None:
    brain, request = exchange(routing="latency", model=model)
    body = json.loads(request.content)

    assert body["model"] == model
    assert body["provider"] == {"sort": "latency"}
    assert brain.last.model == model


def test_latency_routing_preserves_escalated_model_accounting() -> None:
    escalated_model = "deepseek/deepseek-v4-pro:nitro"
    brain, request = exchange(routing="latency", escalate=escalated_model)
    body = json.loads(request.content)

    assert body["model"] == "deepseek/deepseek-v4-pro"
    assert body["provider"] == {"sort": "latency"}
    assert brain.last.provider == "openrouter" and brain.last.model == escalated_model


def test_latency_routing_does_not_change_custom_openrouter_endpoints() -> None:
    brain, request = exchange(routing="latency", base_url="https://custom.example/v1",
                              model=DEFAULT_OPENROUTER_MODEL)
    body = json.loads(request.content)

    assert str(request.url) == "https://custom.example/v1/chat/completions"
    assert body["model"] == DEFAULT_OPENROUTER_MODEL
    assert "provider" not in body
    assert brain.last.provider == "openrouter" and brain.last.model == DEFAULT_OPENROUTER_MODEL


@pytest.mark.parametrize("provider", ["gemini", "vercel", "local"])
def test_latency_routing_does_not_change_gemini_vercel_or_local_requests(provider: str) -> None:
    model = PROVIDERS[provider]["model"] + ":nitro"
    brain, request = exchange(provider=provider, routing="latency", model=model)
    body = json.loads(request.content)

    assert str(request.url) == PROVIDERS[provider]["base_url"] + "/chat/completions"
    assert body["model"] == model
    assert "provider" not in body and "service_tier" not in body
    assert brain.last.provider == provider and brain.last.model == model


@pytest.mark.parametrize("routing", ["default", "nitro", "fast", "latency,default"])
def test_unsupported_routing_values_keep_default_openrouter_semantics(routing: str) -> None:
    brain, request = exchange(routing=routing)
    body = json.loads(request.content)

    assert body["model"] == DEFAULT_OPENROUTER_MODEL
    assert "provider" not in body
    assert brain.last.model == DEFAULT_OPENROUTER_MODEL


@pytest.mark.parametrize(("route", "base_url", "tier"), [
    ("live", None, "priority"), ("live_setup", None, None), ("fast", None, None), ("live", "https://custom.example/v1", None)])
def test_only_a_task_near_the_moment_to_act_pays_for_the_fast_tier_by_itself(
        route: str, base_url: str | None, tier: str | None) -> None:
    _, request = exchange(route=route, base_url=base_url)

    assert json.loads(request.content).get("service_tier") == tier
