from __future__ import annotations

import json
from dataclasses import asdict, replace
from pathlib import Path

import httpx
import pytest

from runtime.escalation import ESCALATION_MODEL
from runtime.intelligence.connection import Connection
from runtime.intelligence.policy import MODELS, VISUAL_MODELS, Policy
from runtime.judge import questions
from runtime.judge.factory import build
from runtime.judge.schema import Evidence
from runtime.judge.settings import JudgeSettings
from runtime.planner import BrainError
from runtime.providers import choose as choose_provider
from tests.planning.test_live_connection import UNAVAILABLE, FakeLive

ACCOUNT = "ollama:Qwen3:30B-Instruct"
PICTURE = "data:image/jpeg;base64,AAAA"
STREAM = 'data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\ndata: [DONE]\n\n'


class FakeMeasurement:
    def sent(self) -> None:
        return None

    def model(self, event: object) -> None:
        return None


def connect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, policy: Policy,
            account: str = ACCOUNT, extra_environment: dict[str, str] | None = None) -> tuple[FakeLive, list[str]]:
    path = tmp_path / "intelligence.json"
    path.write_text(json.dumps(asdict(policy)), encoding="utf-8")
    monkeypatch.setenv("FREEFALL_CLOUD", "1")
    monkeypatch.setenv("FREEFALL_PLANNER", account)
    monkeypatch.setenv("FREEFALL_PLANS", str(tmp_path / "plans.json"))
    for name, value in (extra_environment or {}).items():
        monkeypatch.setenv(name, value)
    live = FakeLive()
    live.measurement = FakeMeasurement()
    warnings: list[str] = []
    Connection(live, tmp_path, warnings.append, choose=choose_provider).refresh()

    return live, warnings


def stale_policy(**changes: object) -> Policy:
    saved = Policy(
        primary="key", fallback="gemini", model=MODELS["key"][0],
        complex_model=MODELS["key"][0], visual_model=VISUAL_MODELS[0],
        recovery_model=MODELS["key"][0], reasoning=True, adaptive=True,
        latency_routing=True, limit_cents=100, alert_percent=75,
    )
    return replace(saved, **changes)


def test_a_stale_routing_policy_never_overrides_an_explicit_local_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    live, warnings = connect(tmp_path, monkeypatch, stale_policy(limit_cents=0))
    dispatch = live.cloud.brain
    brain = dispatch.primary
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text=STREAM)

    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        list(dispatch.plan("en", "drag the selected row", None, []))
        list(dispatch.plan("en", "draw", None, [], picture=PICTURE))
        list(dispatch.plan("en", "play chess", None, [], tier="thinking"))
    finally:
        brain.http.close()

    assert warnings == []
    assert dispatch.controls.policy == Policy(
        primary=ACCOUNT, model="Qwen3:30B-Instruct", alert_percent=75,
    )
    assert dispatch.controls.backup is None
    assert brain.provider == "ollama" and brain.model == "Qwen3:30B-Instruct"
    assert len(requests) == 3
    for request in requests:
        body = json.loads(request.content)
        assert str(request.url) == "http://127.0.0.1:11434/v1/chat/completions"
        assert body["model"] == "Qwen3:30B-Instruct"
        assert "authorization" not in request.headers


def test_a_stale_gemini_live_policy_does_not_block_an_explicit_local_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    live, warnings = connect(tmp_path, monkeypatch, Policy(primary="gemini", gemini_live=True))
    dispatch = live.cloud.brain
    try:
        assert warnings == []
        assert dispatch.controls.policy == Policy(primary=ACCOUNT, model="Qwen3:30B-Instruct")
        assert dispatch.primary.provider == "ollama"
        assert dispatch.primary.model == "Qwen3:30B-Instruct"
    finally:
        dispatch.primary.http.close()


@pytest.mark.parametrize("content", [
    "{not json",
    json.dumps({"primary": "key"}),
    json.dumps(asdict(Policy(primary="groq", model="model-from-yesterday"))),
])
def test_an_invalid_policy_still_blocks_an_explicit_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: str,
) -> None:
    (tmp_path / "intelligence.json").write_text(content, encoding="utf-8")
    monkeypatch.setenv("FREEFALL_CLOUD", "1")
    monkeypatch.setenv("FREEFALL_PLANNER", ACCOUNT)
    monkeypatch.setenv("FREEFALL_PLANS", str(tmp_path / "plans.json"))
    live = FakeLive()
    warnings: list[str] = []
    Connection(live, tmp_path, warnings.append, choose=choose_provider).refresh()

    assert live.cloud is None
    assert warnings == [UNAVAILABLE]


def test_a_preserved_limit_still_blocks_requests_after_a_provider_switch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    live, warnings = connect(
        tmp_path, monkeypatch, stale_policy(),
        "gemini:gemini-3.1-flash-lite", {"GEMINI_API_KEY": "fake-key"},
    )
    dispatch = live.cloud.brain
    brain = dispatch.primary
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text=STREAM)

    month = dispatch.controls.allowance.reserve(dispatch.controls.policy)
    dispatch.controls.allowance.settle(month, 1.01)
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        with pytest.raises(BrainError):
            list(dispatch.plan("en", "press it", None, []))
    finally:
        brain.http.close()

    assert warnings == []
    assert dispatch.controls.policy.limit_cents == 100
    assert dispatch.controls.policy.alert_percent == 75
    assert requests == []


def test_an_exhausted_budget_still_allows_a_local_request_and_preserves_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    live, warnings = connect(tmp_path, monkeypatch, stale_policy())
    dispatch = live.cloud.brain
    brain = dispatch.primary
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text=STREAM)

    month = dispatch.controls.allowance.reserve(dispatch.controls.policy)
    dispatch.controls.allowance.settle(month, 1.01)
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        assert list(dispatch.plan("en", "press it", None, []))[0].verb == "done"
    finally:
        brain.http.close()

    assert warnings == []
    assert dispatch.controls.policy.limit_cents == 100
    assert dispatch.controls.policy.alert_percent == 75
    assert len(requests) == 1


@pytest.mark.parametrize(("account", "provider", "model", "key_variable"), [
    ("openrouter:openai/gpt-6.2-sol", "openrouter", "openai/gpt-6.2-sol", "OPENROUTER_API_KEY"),
    ("gemini:gemini-3.1-flash-lite", "gemini", "gemini-3.1-flash-lite", "GEMINI_API_KEY"),
])
def test_an_explicit_vendor_model_pins_activities_escalation_and_judge_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    account: str, provider: str, model: str, key_variable: str,
) -> None:
    live, warnings = connect(tmp_path, monkeypatch, stale_policy(limit_cents=0), account,
                             {key_variable: "fake-key"})
    dispatch = live.cloud.brain
    brain = dispatch.primary
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        body = json.loads(request.content)
        if body.get("stream") is False:
            return httpx.Response(200, json={"choices": [{"message": {
                "content": json.dumps({"task_done": 0.5}),
            }}]})
        return httpx.Response(200, text=STREAM)

    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        list(dispatch.plan("en", "play chess", None, [], tier="thinking"))
        dispatch.escalate(ESCALATION_MODEL)
        list(dispatch.plan("en", "press it", None, []))
        dispatch.restore()
        judge = build(JudgeSettings(), dispatch)
        judge.decide([questions.task_done()], Evidence(), 1.0)
    finally:
        brain.http.close()

    assert warnings == []
    assert brain.provider == provider and brain.model == model
    assert len(requests) == 3
    assert [json.loads(request.content)["model"] for request in requests] == [model, model, model]
