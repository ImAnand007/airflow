from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from runtime import cloud
from runtime.planner import BrainError, ChatBrain
from runtime.providers import choose, registry
from runtime.providers.generic import ChatProvider


@pytest.mark.parametrize("account, key_name", [("gemini", "GEMINI_API_KEY"), ("vercel", "AI_GATEWAY_API_KEY")])
def test_named_gateways_use_only_their_own_stored_key(account: str, key_name: str, tmp_path: Path) -> None:
    path = str(tmp_path / "settings.json")
    cloud.choose_account(account, path)
    vendor = registry.vendor_for(account)

    assert cloud.allowed(environ={}, path=path, key_stored=lambda: False)
    assert choose(cloud.planner_name(environ={}, path=path)).name == account
    assert ChatProvider(vendor, stored=lambda key: key == key_name).usable()
    assert not ChatProvider(vendor, stored=lambda key: key == "OPENROUTER_API_KEY").usable()


class Exchange:
    def __init__(self, status: int, events: list[object]) -> None:
        self.status = status
        self.events = events
        self.requests: list[httpx.Request] = []

    def respond(self, request: httpx.Request) -> httpx.Response:
        """Replay a response without the network."""
        self.requests.append(request)
        body = "".join("data: " + json.dumps(event) + "\n\n" for event in self.events)

        return httpx.Response(self.status, text=body + "data: [DONE]\n\n")

    def plan(self, provider: str) -> ChatBrain:
        """Run one turn with a fake HTTP transport."""
        brain = ChatBrain(provider=provider, api_key="test")
        brain.http.close()
        brain.log_usage = False
        with httpx.Client(transport=httpx.MockTransport(self.respond)) as client:
            brain.http = client
            list(brain.plan("en", "run", None, [], picture="data:image/jpeg;base64,AAAA"))

        return brain


@pytest.mark.parametrize("provider, endpoint, model", [
    ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.1-flash-lite"),
    ("vercel", "https://ai-gateway.vercel.sh/v1", "google/gemini-3.1-flash-lite"),
])
def test_gateways_isolate_model_and_stream_options(provider: str, endpoint: str, model: str) -> None:
    exchange = Exchange(200, [{"choices": [{"delta": {"content": "done\n"}}]}])

    brain = exchange.plan(provider)
    request, = exchange.requests
    body = json.loads(request.content)

    assert brain.cloud and brain.last.text == "done\n"
    assert not brain.last.usage_reported and brain.last.cost_usd is None
    assert request.url == endpoint + "/chat/completions"
    assert request.headers["Authorization"] == "Bearer test"
    assert body["model"] == model
    assert body["stream_options"] == {"include_usage": True}
    assert {"reasoning", "usage"}.isdisjoint(body)


def test_cost_and_cached_tokens_are_reported_once_when_a_stream_repeats_its_totals() -> None:
    usage = {"prompt_tokens": 11, "completion_tokens": 9, "prompt_tokens_details": {"cached_tokens": 6},
             "completion_tokens_details": {"reasoning_tokens": 2}, "cost": "0.0003"}
    exchange = Exchange(200, [{"usage": usage}, {"usage": usage}])

    call = exchange.plan("openrouter").last

    assert call.usage_reported
    assert (call.prompt_tokens, call.cached_tokens, call.completion_tokens) == (11, 6, 9)
    assert call.reasoning_tokens == 2 and call.cost_usd == 0.0003


def test_counts_outside_the_dashboard_range_are_unknown() -> None:
    exchange = Exchange(200, [{"usage": {"prompt_tokens": 2**31, "completion_tokens": 0}}])

    assert not exchange.plan("gemini").last.usage_reported


def test_vercel_metadata_does_not_erase_token_counts() -> None:
    exchange = Exchange(200, [{"usage": {"prompt_tokens": 3, "completion_tokens": 0}},
                              {"providerMetadata": {"gateway": {"cost": "0.0004"}}}])

    call = exchange.plan("vercel").last

    assert call.usage_reported and call.prompt_tokens == 3 and call.cost_usd == 0.0004


@pytest.mark.parametrize("invalid", [-1, True, "nan", "Infinity", [], {}, 10**400])
def test_invalid_usage_does_not_invent_a_cost_or_valid_token_counts(invalid: object) -> None:
    exchange = Exchange(200, [{"usage": {"prompt_tokens": invalid, "completion_tokens": 0, "cost": invalid}}])

    call = exchange.plan("gemini").last

    assert not call.usage_reported and call.cost_usd is None


@pytest.mark.parametrize("code", [401, 403, 429, 500])
def test_http_errors_retain_status_but_never_include_a_response_body(code: int) -> None:
    exchange = Exchange(code, [{"error": "secret"}])

    with pytest.raises(BrainError) as failure:
        exchange.plan("vercel")

    assert failure.value.status_code == code
    assert "secret" not in str(failure.value)


def test_inline_errors_report_quota_without_provider_text() -> None:
    exchange = Exchange(200, [{"error": {"message": "secret", "code": "rate_limit_exceeded"}}])

    with pytest.raises(BrainError) as failure:
        exchange.plan("gemini")

    assert failure.value.status_code == 429
    assert "secret" not in str(failure.value)
