from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import httpx
import pytest

from runtime.intelligence.connection import Connection
from runtime.intelligence.policy import MODELS, VISUAL_MODELS, Policy
from runtime.providers import choose as choose_provider
from tests.planning.test_live_connection import FakeLive

ACCOUNT = "ollama:Qwen3:30B-Instruct"
PICTURE = "data:image/jpeg;base64,AAAA"
STREAM = 'data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\ndata: [DONE]\n\n'


class FakeMeasurement:
    def sent(self) -> None:
        return None

    def model(self, event: object) -> None:
        return None


def connect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, policy: Policy,
            account: str = ACCOUNT) -> tuple[FakeLive, list[str]]:
    path = tmp_path / "intelligence.json"
    path.write_text(json.dumps(asdict(policy)), encoding="utf-8")
    monkeypatch.setenv("FREEFALL_CLOUD", "1")
    monkeypatch.setenv("FREEFALL_PLANNER", account)
    monkeypatch.setenv("FREEFALL_PLANS", str(tmp_path / "plans.json"))
    live = FakeLive()
    live.measurement = FakeMeasurement()
    warnings: list[str] = []
    Connection(live, tmp_path, warnings.append, choose=choose_provider).refresh()

    return live, warnings


def test_a_stale_routing_policy_never_overrides_an_explicit_local_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    stale = Policy(
        primary="key", fallback="gemini", complex_model=MODELS["key"][0],
        visual_model=VISUAL_MODELS[0], recovery_model=MODELS["key"][0],
        reasoning=True, adaptive=True, latency_routing=True, limit_cents=100,
    )
    live, warnings = connect(tmp_path, monkeypatch, stale)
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
    finally:
        brain.http.close()

    assert warnings == []
    assert dispatch.controls.policy == Policy()
    assert dispatch.controls.backup is None
    assert brain.provider == "ollama" and brain.model == "Qwen3:30B-Instruct"
    assert len(requests) == 2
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
        assert dispatch.controls.policy == Policy()
        assert dispatch.primary.provider == "ollama"
        assert dispatch.primary.model == "Qwen3:30B-Instruct"
    finally:
        dispatch.primary.http.close()


def test_a_stale_policy_with_an_unknown_old_model_does_not_block_an_explicit_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    live, warnings = connect(
        tmp_path, monkeypatch, Policy(primary="groq", model="model-from-yesterday"),
    )
    dispatch = live.cloud.brain
    try:
        assert warnings == []
        assert dispatch.primary.provider == "ollama"
        assert dispatch.primary.model == "Qwen3:30B-Instruct"
    finally:
        dispatch.primary.http.close()
