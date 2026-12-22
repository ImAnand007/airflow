from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from runtime.intelligence.dispatch import Controls, VisualDispatch
from runtime.intelligence.policy import Policy
from runtime.model_options import DISABLED_REASONING
from runtime.planner import PROVIDERS, ChatBrain

from tests.support.template_server import does_not_know_templates

PICTURE = "data:image/jpeg;base64,AAAA"
STREAM = 'data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\ndata: [DONE]\n\n'


class FakeAllowance:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.reserves = 0

    def reserve(self, policy: Policy) -> str | None:
        self.reserves += 1

        return None

    def settle(self, month: str | None, cost: float | None) -> None:
        return None


class FakeMeasurement:
    def __init__(self) -> None:
        self.sent_calls = 0
        self.model_calls = 0

    def sent(self) -> None:
        self.sent_calls += 1

    def model(self, event: object) -> None:
        self.model_calls += 1


@pytest.fixture(autouse=True)
def clear_look_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FREEFALL_LOOK_MODEL", raising=False)


def make_brain(provider: str, model: str, bodies: list[dict[str, object]], *,
               base_url: str | None = None) -> ChatBrain:
    def respond(request: httpx.Request) -> httpx.Response:
        unknown = does_not_know_templates(request)
        if unknown is not None:
            return unknown
        bodies.append(json.loads(request.content))

        return httpx.Response(200, text=STREAM)

    api_key = None if provider == "local" else "fake"
    brain = ChatBrain(provider, model=model, base_url=base_url, api_key=api_key)
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(respond))
    brain.log_usage = False

    return brain


def plan_once(provider: str, model: str, *, picture: str | None = None,
              base_url: str | None = None) -> tuple[ChatBrain, list[dict[str, object]]]:
    bodies: list[dict[str, object]] = []
    brain = make_brain(provider, model, bodies, base_url=base_url)
    try:
        list(brain.plan("en", "press Red", None, [], picture=picture))
    finally:
        brain.http.close()

    return brain, bodies


@pytest.mark.parametrize(("provider", "model", "base_url"), [
    ("openrouter", "openai/gpt-6.1-terra", None),
    ("openrouter", "anthropic/claude-sonnet-5:nitro", None),
    ("openrouter", "openai/gpt-6.1-terra", "https://custom.example/v1"),
    ("vercel", "openai/gpt-6.1-terra", None),
    ("vercel", "anthropic/claude-sonnet-5", None),
    ("local", "openai/gpt-6.1-terra", None),
    ("compatible", "openai/gpt-6.2-sol", "https://custom.example/v1"),
])
def test_temperature_is_omitted_for_a_family_that_rejects_it_on_every_provider(
    provider: str, model: str, base_url: str | None,
) -> None:
    _, bodies = plan_once(provider, model, base_url=base_url)

    assert len(bodies) == 1
    assert "temperature" not in bodies[0]


@pytest.mark.parametrize(("provider", "model", "base_url"), [
    ("openrouter", PROVIDERS["openrouter"]["model"], None),
    ("openrouter", "google/gemini-3.5-flash", None),
    ("vercel", "google/gemini-3.5-flash", None),
    ("gemini", "gemini-3.1-flash-lite", None),
    ("local", "local", None),
    ("compatible", "custom/plain-model", "https://custom.example/v1"),
])
def test_temperature_stays_for_a_family_that_accepts_it(
    provider: str, model: str, base_url: str | None,
) -> None:
    brain, bodies = plan_once(provider, model, base_url=base_url)

    assert bodies[0]["temperature"] == brain.temperature


def test_omitting_temperature_keeps_openrouter_usage_and_reasoning() -> None:
    _, bodies = plan_once("openrouter", "openai/gpt-6.1-terra")

    assert bodies[0]["usage"] == {"include": True}
    assert bodies[0]["reasoning"] == {"enabled": False}
    assert bodies[0]["max_tokens"] == 700


@pytest.mark.parametrize("model", [
    "anthropic/claude-sonnet-5.5", "anthropic/claude-opus-5.5",
])
def test_claude_models_keep_temperature_out_and_ask_for_room_for_its_reasoning(model: str) -> None:
    for provider in ("openrouter", "vercel"):
        _, bodies = plan_once(provider, model)
        body = bodies[0]

        assert "temperature" not in body
        assert body["max_tokens"] >= 4096

    _, bodies = plan_once("openrouter", model)

    assert bodies[0]["reasoning"] == {"effort": "low"}


def test_a_haiku_claude_model_keeps_its_room_but_turns_reasoning_off() -> None:
    _, bodies = plan_once("openrouter", "anthropic/claude-haiku-5.5:nitro")

    body = bodies[0]
    assert "temperature" not in body
    assert body["max_tokens"] >= 4096
    assert body["reasoning"] == DISABLED_REASONING


def test_a_claude_model_on_another_gateway_gets_no_reasoning_block_at_all() -> None:
    _, bodies = plan_once("vercel", "anthropic/claude-sonnet-5.5")

    assert "reasoning" not in bodies[0] and "temperature" not in bodies[0]


def test_a_picture_refused_by_an_unknown_model_is_retried_once_without_it() -> None:
    responses = [httpx.Response(400, json={"error": "images"}), httpx.Response(400, json={"error": "images"}),
                 httpx.Response(200, text=STREAM), httpx.Response(200, text=STREAM)]
    bodies: list[dict[str, object]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))

        return responses.pop(0)

    brain = ChatBrain("openrouter", model="custom/text-only-model", api_key="fake")
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        list(brain.plan("en", "look", None, [], picture=PICTURE))

        assert len(bodies) == 3
        assert isinstance(bodies[0]["messages"][-1]["content"], list)
        assert isinstance(bodies[1]["messages"][-1]["content"], list)
        assert isinstance(bodies[2]["messages"][-1]["content"], str)
        assert "look" in bodies[2]["messages"][-1]["content"]
        assert brain.last.has_picture is False

        list(brain.plan("en", "look", None, [], picture=PICTURE))
        assert len(bodies) == 4
        assert isinstance(bodies[3]["messages"][-1]["content"], str)
        assert brain.last.picture_omitted is True
    finally:
        brain.http.close()


def test_direct_picture_for_a_known_text_only_model_is_sent_without_it() -> None:
    bodies: list[dict[str, object]] = []
    brain = make_brain("openrouter", "deepseek/deepseek-v4-pro", bodies)
    try:
        list(brain.plan("en", "draw", None, [], picture=PICTURE))
    finally:
        brain.http.close()

    assert len(bodies) == 1
    assert isinstance(bodies[0]["messages"][-1]["content"], str)
    assert brain.last.has_picture is False
    assert brain.last.picture_omitted is True


def test_a_text_only_look_override_drops_the_picture_and_keeps_the_element_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FREEFALL_LOOK_MODEL", "deepseek/deepseek-v4-pro")
    bodies: list[dict[str, object]] = []
    brain = make_brain("openrouter", PROVIDERS["openrouter"]["model"], bodies)
    try:
        list(brain.plan("en", "draw", None, [], picture=PICTURE))
    finally:
        brain.http.close()

    assert len(bodies) == 1
    assert bodies[0]["model"] == "deepseek/deepseek-v4-pro"
    assert isinstance(bodies[0]["messages"][-1]["content"], str)
    assert "draw" in bodies[0]["messages"][-1]["content"]


@pytest.mark.parametrize(("account", "provider"), [("key", "openrouter"), ("vercel", "vercel")])
def test_dispatch_sends_a_text_only_picture_turn_without_the_picture(
    tmp_path: Path, account: str, provider: str,
) -> None:
    bodies: list[dict[str, object]] = []
    brain = make_brain(provider, "deepseek/deepseek-v4-pro", bodies)
    allowance = FakeAllowance(tmp_path / "usage.sqlite3")
    measurement = FakeMeasurement()
    policy = Policy(primary=account, model="deepseek/deepseek-v4-pro")
    controls = Controls(policy, allowance, measurement, lambda: True)
    dispatch = VisualDispatch(brain, controls)
    try:
        list(dispatch.plan("en", "draw", None, [], picture=PICTURE))
    finally:
        brain.http.close()

    assert len(bodies) == 1
    assert isinstance(bodies[0]["messages"][-1]["content"], str)
    assert allowance.reserves == 1
    assert (measurement.sent_calls, measurement.model_calls) == (1, 1)


def test_unknown_custom_model_with_picture_still_reaches_the_wire() -> None:
    _, bodies = plan_once("openrouter", "custom/unknown-model", picture=PICTURE)

    assert len(bodies) == 1
    assert bodies[0]["model"] == "custom/unknown-model"
    assert isinstance(bodies[0]["messages"][-1]["content"], list)


def test_known_visual_model_keeps_picture_requests() -> None:
    _, bodies = plan_once("vercel", "google/gemini-3.1-flash-lite", picture=PICTURE)

    assert len(bodies) == 1
