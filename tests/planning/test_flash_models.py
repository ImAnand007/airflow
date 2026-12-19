from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date
from pathlib import Path

import httpx
import pytest

from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls, VisualDispatch
from runtime.intelligence.policy import (
    API_ACCOUNTS,
    FLASH,
    GEMINI_3_5_FLASH_LITE,
    GEMINI_3_8_FLASH,
    LITE,
    MODELS,
    ROUTING_MODELS,
    VISUAL_MODELS,
    Policy,
    read_policy,
    supports_picture,
)
from runtime.intelligence.pricing import charge
from runtime.measurement import Measurement
from runtime.metrics import Store
from runtime.planner import BrainError, Call, ChatBrain

GOOGLE_FLASH_LITE = "google/" + GEMINI_3_5_FLASH_LITE
GOOGLE_FLASH_3_8 = "google/" + GEMINI_3_8_FLASH


class Gateway:
    def __init__(self, provider: str, model: str, policy: Policy, path: Path) -> None:
        self.requests: list[httpx.Request] = []
        self.measurement = Measurement(Store(path))
        brain = ChatBrain(provider, model=model, api_key="fake")
        brain.http.close()
        brain.http = httpx.Client(transport=httpx.MockTransport(self.respond))
        controls = Controls(policy, Allowance(path), self.measurement, lambda: True)
        self.dispatch = VisualDispatch(brain, controls)

    def respond(self, request: httpx.Request) -> httpx.Response:
        """Keep the wire body in memory without contacting a provider."""
        self.requests.append(request)
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\ndata: [DONE]\n\n')

    def close(self) -> None:
        """Release the fake transport and flush the metrics database."""
        self.measurement.close()
        self.dispatch.primary.http.close()


def test_new_models_keep_the_expected_order_for_each_provider() -> None:
    assert VISUAL_MODELS[:7] == (
        MODELS["key"][0], MODELS["key"][1], "google/" + FLASH, GOOGLE_FLASH_LITE, GOOGLE_FLASH_3_8,
        "openai/gpt-6.1-terra", "anthropic/claude-sonnet-5",
    )
    assert ROUTING_MODELS == MODELS["key"]
    assert ROUTING_MODELS[-1] == "deepseek/deepseek-v4-pro"
    assert "deepseek/deepseek-v4-pro" not in VISUAL_MODELS
    assert MODELS["vercel"][0] == "google/" + LITE
    assert MODELS["vercel"][-1] == "google/" + FLASH
    assert MODELS["gemini"][0] == LITE
    assert MODELS["gemini"][-1] == FLASH


@pytest.mark.parametrize(("account", "model"), [
    ("key", GOOGLE_FLASH_LITE), ("key", GOOGLE_FLASH_3_8),
    ("vercel", GOOGLE_FLASH_LITE), ("vercel", GOOGLE_FLASH_3_8),
    ("gemini", GEMINI_3_5_FLASH_LITE), ("gemini", GEMINI_3_8_FLASH),
])
def test_new_models_round_trip_for_their_provider(tmp_path: Path, account: str, model: str) -> None:
    path = tmp_path / "intelligence.json"
    policy = Policy(primary=account, model=model)
    path.write_text(json.dumps(asdict(policy)))

    assert read_policy(path) == policy


@pytest.mark.parametrize("field", ["visual_model", "complex_model", "recovery_model"])
@pytest.mark.parametrize("model", [GOOGLE_FLASH_LITE, GOOGLE_FLASH_3_8])
def test_new_models_are_valid_for_every_openrouter_role(tmp_path: Path, field: str, model: str) -> None:
    path = tmp_path / "intelligence.json"
    policy = {
        "visual_model": Policy(primary="key", visual_model=model),
        "complex_model": Policy(primary="key", complex_model=model),
        "recovery_model": Policy(primary="key", recovery_model=model),
    }[field]
    path.write_text(json.dumps(asdict(policy)))

    assert read_policy(path) == policy


def test_default_profiles_keep_their_models_for_every_provider() -> None:
    expected_precise = {"key": "google/" + FLASH, "vercel": "google/" + FLASH, "gemini": FLASH}
    for account in ("key", "vercel", "gemini"):
        assert Policy(primary=account, profile="fast").selection(account) == MODELS[account][0]
        assert Policy(primary=account, profile="precise").selection(account) == expected_precise[account]
        assert Policy(primary=account, profile="balanced").selection(account) is None


@pytest.mark.parametrize(("account", "model"), [
    ("key", GEMINI_3_5_FLASH_LITE), ("key", GEMINI_3_8_FLASH),
    ("vercel", GEMINI_3_5_FLASH_LITE), ("vercel", GEMINI_3_8_FLASH),
    ("gemini", GOOGLE_FLASH_LITE), ("gemini", GOOGLE_FLASH_3_8),
    ("key", GOOGLE_FLASH_3_8 + "-live"), ("vercel", GOOGLE_FLASH_LITE + "-live"),
    ("gemini", GEMINI_3_8_FLASH + "-live"), ("gemini", GEMINI_3_5_FLASH_LITE + "-live"),
])
def test_wrong_provider_and_live_models_are_rejected(tmp_path: Path, account: str, model: str) -> None:
    path = tmp_path / "intelligence.json"
    path.write_text(json.dumps(asdict(Policy(primary=account, model=model))))

    with pytest.raises(ValueError):
        read_policy(path)


def test_dispatch_sends_configured_new_models_on_the_openrouter_wire(tmp_path: Path) -> None:
    policy = Policy(
        primary="key", visual_model=GOOGLE_FLASH_LITE, complex_model=GOOGLE_FLASH_3_8,
        recovery_model=GOOGLE_FLASH_3_8, reasoning=True,
    )
    gateway = Gateway("openrouter", MODELS["key"][0], policy, tmp_path / "usage.sqlite3")
    try:
        list(gateway.dispatch.plan("en", "draw", None, [], picture="picture"))
        list(gateway.dispatch.plan("en", "drag the selected row", None, []))
        gateway.dispatch.escalate("openai/gpt-6.1-terra")
        list(gateway.dispatch.plan("en", "press Red", None, []))
    finally:
        gateway.close()

    bodies = [json.loads(request.content) for request in gateway.requests]
    assert [body["model"] for body in bodies] == [GOOGLE_FLASH_LITE, GOOGLE_FLASH_3_8, GOOGLE_FLASH_3_8]


@pytest.mark.parametrize(("account", "provider", "model"), [
    (account, "openrouter" if account == "key" else account, model)
    for account in API_ACCOUNTS for model in MODELS[account]
])
def test_configured_models_reach_their_provider_wire(
    tmp_path: Path, account: str, provider: str, model: str,
) -> None:
    policy = Policy(primary=account, model=model)
    selected = policy.selection(account)
    assert selected == model

    gateway = Gateway(provider, selected, policy, tmp_path / "usage.sqlite3")
    try:
        list(gateway.dispatch.plan("en", "press Red", None, []))
        if supports_picture(account, model):
            list(gateway.dispatch.plan("en", "draw", None, [], picture="picture"))
            assert len(gateway.requests) == 2
        else:
            with pytest.raises(BrainError, match="images"):
                list(gateway.dispatch.plan("en", "draw", None, [], picture="picture"))
            assert len(gateway.requests) == 1
    finally:
        gateway.close()

    for request in gateway.requests:
        body = json.loads(request.content)
        assert body["model"] == model
        if model.startswith(("openai/gpt-6", "anthropic/claude-")):
            assert "temperature" not in body


def test_reported_cost_is_preferred_over_estimated_rates() -> None:
    call = Call(
        provider="gemini", model=GEMINI_3_8_FLASH, prompt_tokens=1_000_000, completion_tokens=1_000_000,
        cost_usd=0.125, usage_reported=True,
    )

    assert charge(call, date(2026, 12, 31)) == 0.125


@pytest.mark.parametrize(("provider", "model", "expected"), [
    ("gemini", GEMINI_3_5_FLASH_LITE, 0.65),
    ("vercel", GOOGLE_FLASH_LITE, 0.65),
    ("openrouter", GOOGLE_FLASH_3_8, 1.125),
])
def test_estimated_charge_uses_each_models_rates(
    provider: str, model: str, expected: float,
) -> None:
    call = Call(
        provider=provider, model=model, prompt_tokens=500_000, completion_tokens=200_000, usage_reported=True,
    )

    assert charge(call, date(2026, 12, 31)) == pytest.approx(expected)


@pytest.mark.parametrize(("today", "expected"), [
    (date(2026, 12, 30), 4.50),
    (date(2026, 12, 31), 4.50),
    (date(2027, 1, 1), 9.00),
    (date(2027, 1, 2), 9.00),
])
def test_gemini_3_8_flash_price_changes_on_the_new_year(today: date, expected: float) -> None:
    call = Call(
        provider="openrouter", model=GOOGLE_FLASH_3_8, prompt_tokens=1_000_000,
        completion_tokens=1_000_000, usage_reported=True,
    )

    assert charge(call, today) == pytest.approx(expected)


@pytest.mark.parametrize(("provider", "model"), [
    ("gemini", GOOGLE_FLASH_3_8), ("vercel", GEMINI_3_8_FLASH), ("openrouter", GEMINI_3_5_FLASH_LITE),
])
def test_estimated_charge_rejects_a_model_on_the_wrong_provider(provider: str, model: str) -> None:
    call = Call(
        provider=provider, model=model, prompt_tokens=1_000_000, completion_tokens=1_000_000,
        usage_reported=True,
    )

    assert charge(call, date(2026, 12, 31)) is None


def test_estimated_charge_requires_reported_usage() -> None:
    call = Call(
        provider="gemini", model=GEMINI_3_5_FLASH_LITE, prompt_tokens=1_000_000, completion_tokens=1_000_000,
    )

    assert charge(call, date(2026, 12, 31)) is None
