from __future__ import annotations

import json
from pathlib import Path

from runtime import longtask
from runtime.intelligence.catalog import FAST, THINKING
from runtime.intelligence.policy import Policy, tier_model
from tests.planning.test_adaptive import DEFAULT_MODEL, Gateway

PLAIN = Policy(primary="key")
PINNED = Policy(primary="key", model="google/gemini-3.5-flash")
LENGTHENED = [longtask.LENGTHENED.format(rounds=40)]


def sent(gateway: Gateway, tier: str | None = None, history: list[str] | None = None) -> dict[str, object]:
    gateway.dispatch.tier = tier
    list(gateway.dispatch.plan("en", "do the thing", None, list(history or [])))

    return json.loads(gateway.requests[-1].content)


def test_a_command_sends_the_fast_recommendation_with_reasoning_off(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", PLAIN)
    try:
        body = sent(gateway, FAST)
    finally:
        gateway.close()

    assert body["model"] == tier_model("key", FAST) == DEFAULT_MODEL
    assert body["reasoning"] == {"enabled": False}


def test_a_task_sends_the_balanced_recommendation_at_low_effort(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", PLAIN)
    try:
        body = sent(gateway, THINKING)
    finally:
        gateway.close()

    assert body["model"] == tier_model("key", THINKING)
    assert body["reasoning"] == {"effort": "low"}


def test_a_promoted_command_switches_to_the_thinking_tier(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", PLAIN)
    try:
        first = sent(gateway, FAST)
        promoted = sent(gateway, FAST, LENGTHENED)
    finally:
        gateway.close()

    assert first["model"] == DEFAULT_MODEL
    assert promoted["model"] == tier_model("key", THINKING)


def test_the_promotion_does_not_leak_into_the_next_command(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", PLAIN)
    try:
        sent(gateway, FAST, LENGTHENED)
        fresh = sent(gateway, FAST)
    finally:
        gateway.close()

    assert fresh["model"] == DEFAULT_MODEL


def test_an_explicit_model_wins_for_a_task(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", PINNED)
    try:
        body = sent(gateway, THINKING)
    finally:
        gateway.close()

    assert body["model"] == PINNED.model
    assert body["reasoning"] == {"effort": "low"}


def test_the_session_report_route_names_the_tier(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", PLAIN)
    try:
        sent(gateway, FAST)
        command = gateway.dispatch.last
        sent(gateway, THINKING)
        task = gateway.dispatch.last
    finally:
        gateway.close()

    assert command.route == FAST and command.model == DEFAULT_MODEL
    assert task.route == THINKING and task.model == tier_model("key", THINKING)
