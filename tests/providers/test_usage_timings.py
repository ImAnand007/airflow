from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from runtime.planner import PROVIDERS, ChatBrain

from tests.support.template_server import does_not_know_templates

DEFAULT_OPENROUTER_MODEL = PROVIDERS["openrouter"]["model"]
PICTURE = "data:image/jpeg;base64,AAAA"
STREAM = (
    'data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\n'
    'data: {"usage":{"prompt_tokens":3,"completion_tokens":1,"cost":"0.0002"}}\n\n'
    "data: [DONE]\n\n"
)


def plan_exchange(provider: str = "openrouter", *, routing: str = "", model: str | None = None,
                  base_url: str | None = None, picture: str | None = None) -> tuple[ChatBrain, dict[str, object]]:
    bodies: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        unknown = does_not_know_templates(request)
        if unknown is not None:
            return unknown
        bodies.append(json.loads(request.content))
        return httpx.Response(200, text=STREAM)

    api_key = None if provider == "local" else "test-key"
    brain = ChatBrain(provider=provider, model=model or PROVIDERS[provider]["model"], base_url=base_url,
                      api_key=api_key, routing=routing)
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(handler))
    brain.log_usage = False
    try:
        list(brain.plan("en", "run the private command", None, [], picture=picture, system="private instructions"))
    finally:
        brain.http.close()

    assert len(bodies) == 1
    return brain, bodies[0]


def write_usage_log(brain: ChatBrain, path: Path) -> dict[str, object]:
    brain._log(brain.last, "en", path=str(path))

    return json.loads(path.read_text(encoding="utf-8").splitlines()[-1])


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point the user's home at a temporary folder so the real Mac is never read."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))


def test_usage_log_records_first_token_and_first_line_timings(tmp_path: Path) -> None:
    brain, _ = plan_exchange()

    row = write_usage_log(brain, tmp_path / "usage.jsonl")

    assert brain.last.ms_first_token is not None
    assert row["ms_first_token"] == brain.last.ms_first_token
    assert row["ms_first_line"] == brain.last.ms_first_line
    assert row["ms_first_token"] <= row["ms_total"]


def test_usage_log_records_nitro_routing_and_the_original_model(tmp_path: Path) -> None:
    brain, body = plan_exchange()

    row = write_usage_log(brain, tmp_path / "usage.jsonl")

    assert DEFAULT_OPENROUTER_MODEL.endswith(":nitro")
    assert body["model"] == DEFAULT_OPENROUTER_MODEL
    assert row["model"] == DEFAULT_OPENROUTER_MODEL
    assert row["routing"] == "nitro"


def test_usage_log_records_latency_routing_while_keeping_the_original_model(tmp_path: Path) -> None:
    brain, body = plan_exchange(routing="latency")

    row = write_usage_log(brain, tmp_path / "usage.jsonl")

    assert body["model"] == DEFAULT_OPENROUTER_MODEL.removesuffix(":nitro")
    assert body["provider"] == {"sort": "latency"}
    assert brain.last.model == DEFAULT_OPENROUTER_MODEL
    assert row["model"] == DEFAULT_OPENROUTER_MODEL
    assert row["routing"] == "latency"


def test_usage_log_records_latency_routing_without_a_nitro_suffix(tmp_path: Path) -> None:
    model = "deepseek/deepseek-v4-pro"
    brain, body = plan_exchange(routing="latency", model=model)

    row = write_usage_log(brain, tmp_path / "usage.jsonl")

    assert body["model"] == model
    assert body["provider"] == {"sort": "latency"}
    assert row["model"] == model
    assert row["routing"] == "latency"


def test_usage_log_records_default_routing_for_an_openrouter_model_without_routing_hint(tmp_path: Path) -> None:
    model = "deepseek/deepseek-v4-pro"
    brain, body = plan_exchange(model=model)

    row = write_usage_log(brain, tmp_path / "usage.jsonl")

    assert body["model"] == model
    assert "provider" not in body
    assert row["model"] == model
    assert row["routing"] == "default"


def test_usage_log_records_custom_openrouter_route_from_the_sent_body(tmp_path: Path) -> None:
    brain, body = plan_exchange(routing="latency", base_url="https://custom.example/v1")

    row = write_usage_log(brain, tmp_path / "usage.jsonl")

    assert body["model"] == DEFAULT_OPENROUTER_MODEL
    assert "provider" not in body
    assert row["model"] == DEFAULT_OPENROUTER_MODEL
    assert row["routing"] == "nitro"


@pytest.mark.parametrize("provider", ["gemini", "vercel", "local"])
def test_usage_log_uses_neutral_route_for_other_providers(provider: str, tmp_path: Path) -> None:
    model = PROVIDERS[provider]["model"] + ":nitro"
    brain, body = plan_exchange(provider=provider, routing="latency", model=model)

    row = write_usage_log(brain, tmp_path / "usage.jsonl")

    assert body["model"] == model
    assert "provider" not in body
    assert row["model"] == model
    assert row["routing"] == "default"


@pytest.mark.parametrize(("picture", "expected"), [(None, False), (PICTURE, True)])
def test_usage_log_records_whether_the_request_had_a_picture(picture: str | None, expected: bool,
                                                             tmp_path: Path) -> None:
    brain, body = plan_exchange(picture=picture)
    path = tmp_path / "usage.jsonl"

    row = write_usage_log(brain, path)
    text = path.read_text(encoding="utf-8")

    assert isinstance(body["messages"][-1]["content"], list) is expected
    assert row["picture"] is expected
    assert PICTURE not in text


def test_usage_log_holds_metadata_without_payload_or_endpoint(tmp_path: Path) -> None:
    brain, _ = plan_exchange(routing="latency", base_url="https://custom.example/private/v1", picture=PICTURE)
    path = tmp_path / "usage.jsonl"

    row = write_usage_log(brain, path)
    text = path.read_text(encoding="utf-8")

    assert set(row) == {"t", "lang", "provider", "model", "routing", "picture", "cloud", "prompt_tokens",
                        "cached_tokens", "completion_tokens", "cost_usd", "ms_first_token", "ms_first_line",
                        "ms_total", "elements_sent", "elements_dropped", "picture_omitted", "cut", "tier"}
    assert row["routing"] == "nitro" and row["picture"] is True
    for secret in (PICTURE, "custom.example", "private/v1", "run the private command", "private instructions"):
        assert secret not in text
