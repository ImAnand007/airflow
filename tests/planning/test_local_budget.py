from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from runtime.errors import BrainError, Interrupted
from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls, Dispatch
from runtime.intelligence.policy import Policy
from runtime.measurement import Measurement
from runtime.metrics import Store
from runtime.planner import ChatBrain

from tests.support.template_server import does_not_know_templates


def month() -> datetime:
    return datetime(2026, 12, 1, tzinfo=timezone.utc)


class Gateway:
    def __init__(self, provider: str, model: str | None = None) -> None:
        self.brain = ChatBrain(provider, model=model, api_key="fake")
        self.brain.http.close()
        self.brain.http = httpx.Client(transport=httpx.MockTransport(self.respond))
        self.status = 200
        self.calls = 0

    def respond(self, request: httpx.Request) -> httpx.Response:
        unknown = does_not_know_templates(request)
        if unknown is not None:
            return unknown
        self.calls += 1
        text = 'data: {"choices":[{"delta":{"content":"done\\n"}}]}\n'
        usage = 'data: {"usage":{"prompt_tokens":100,"completion_tokens":20}}\n'
        return httpx.Response(self.status, text=text + usage + "data: [DONE]\n")


def controls(path: Path, policy: Policy, current: bool = True) -> Controls:
    measurement = Measurement(Store(path))
    return Controls(policy, Allowance(path, month), measurement, lambda: current)


def allowance_rows(path: Path) -> list[tuple[float, int, int]]:
    with sqlite3.connect(path) as database:
        exists = database.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='allowance'"
        ).fetchone()
        if not exists:
            return []
        return database.execute("SELECT usd, pending, incomplete FROM allowance").fetchall()


def spend_to_limit(path: Path, policy: Policy) -> None:
    allowance = Allowance(path, month)
    settled = allowance.reserve(policy)
    allowance.settle(settled, 1.0)


@pytest.mark.parametrize(
    "provider,model",
    [("local", None), ("ollama", "qwen"), ("lmstudio", "qwen")],
)
def test_local_calls_skip_the_api_allowance_under_a_monthly_limit(
    tmp_path: Path, provider: str, model: str | None
) -> None:
    path = tmp_path / "usage.sqlite3"
    gateway = Gateway(provider, model)
    policy = Policy(limit_cents=100)
    controlled = controls(path, policy)
    dispatch = Dispatch(gateway.brain, controlled)

    for _ in range(2):
        assert list(dispatch.plan("en", "request", None, []))[0].verb == "done"

    controlled.measurement.close()
    assert gateway.calls == 2
    assert allowance_rows(path) == []


def test_a_remote_fake_is_still_blocked_by_the_monthly_limit(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    policy = Policy(limit_cents=1)
    spend_to_limit(path, policy)
    gateway = Gateway("openrouter")
    controlled = controls(path, policy)
    dispatch = Dispatch(gateway.brain, controlled)

    with pytest.raises(BrainError, match="Monthly API budget"):
        list(dispatch.plan("en", "request", None, []))

    controlled.measurement.close()
    assert gateway.calls == 0


def test_a_cloud_account_on_a_loopback_endpoint_is_still_limited(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    policy = Policy(limit_cents=1)
    spend_to_limit(path, policy)
    gateway = Gateway("openrouter")
    gateway.brain.base_url = "http://127.0.0.1:9999/v1"
    controlled = controls(path, policy)
    dispatch = Dispatch(gateway.brain, controlled)

    with pytest.raises(BrainError, match="Monthly API budget"):
        list(dispatch.plan("en", "request", None, []))

    controlled.measurement.close()
    assert gateway.calls == 0


def test_a_local_brain_whose_endpoint_is_not_loopback_is_still_limited(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    policy = Policy(limit_cents=1)
    spend_to_limit(path, policy)
    gateway = Gateway("local")
    gateway.brain.base_url = "https://example.com/v1"
    controlled = controls(path, policy)
    dispatch = Dispatch(gateway.brain, controlled)

    with pytest.raises(BrainError, match="Monthly API budget"):
        list(dispatch.plan("en", "request", None, []))

    controlled.measurement.close()
    assert gateway.calls == 0


def test_a_remote_backup_after_a_local_failure_is_still_limited(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    policy = Policy(limit_cents=1)
    spend_to_limit(path, policy)
    primary = Gateway("local")
    primary.status = 429
    backup = Gateway("vercel")
    controlled = replace(controls(path, policy), backup=lambda: backup.brain)
    dispatch = Dispatch(primary.brain, controlled)

    with pytest.raises(BrainError, match="Monthly API budget"):
        list(dispatch.plan("en", "request", None, []))

    controlled.measurement.close()
    assert primary.calls >= 1
    assert backup.calls == 0


def test_a_local_call_still_honors_the_active_account_stop_guard(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    gateway = Gateway("local")
    controlled = controls(path, Policy(limit_cents=100), current=False)
    dispatch = Dispatch(gateway.brain, controlled)

    with pytest.raises(Interrupted):
        list(dispatch.plan("en", "request", None, []))

    controlled.measurement.close()
    assert gateway.calls == 0
