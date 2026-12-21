from __future__ import annotations

import json
from pathlib import Path

from runtime import longtask, model_options
from runtime.escalation import ESCALATION_MODEL
from runtime.intelligence.catalog import FAST, THINKING
from runtime.intelligence.policy import Policy, tier_model
from tests.planning.test_adaptive import DEFAULT_MODEL, Gateway
from tests.planning.test_flash_models import Gateway as WireGateway

PLAIN = Policy(primary="key")
PINNED = Policy(primary="key", model="google/gemini-3.5-flash")
THINKING_POLICY = Policy(primary="key", reasoning=True)
SAME_MODEL_RECOVERY = Policy(primary="key", recovery_model=DEFAULT_MODEL)
LENGTHENED = [longtask.LENGTHENED.format(rounds=40)]


def sent(gateway: Gateway, tier: str | None = None, history: list[str] | None = None,
         transcript: str = "do the thing") -> dict[str, object]:
    gateway.dispatch.tier = tier
    list(gateway.dispatch.plan("en", transcript, None, list(history or [])))

    return json.loads(gateway.requests[-1].content)


def test_a_command_sends_the_fast_recommendation_with_reasoning_off(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", PLAIN)
    try:
        body = sent(gateway, FAST)
    finally:
        gateway.close()

    assert body["model"] == tier_model("key", FAST) == DEFAULT_MODEL
    assert body["reasoning"] == {"enabled": False}


def test_a_task_sends_the_balanced_recommendation_without_turning_reasoning_on(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", PLAIN)
    try:
        body = sent(gateway, THINKING)
    finally:
        gateway.close()

    model = tier_model("key", THINKING)
    assert body["model"] == model
    assert body["reasoning"] == {"effort": "low"}
    assert model_options.rejects_disabled_reasoning("openrouter", model)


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
        limit = gateway.dispatch.primary.max_tokens
    finally:
        gateway.close()

    assert body["model"] == PINNED.model
    assert body["reasoning"] == {"enabled": False}
    assert body["max_tokens"] == limit


def test_asking_for_reasoning_sends_low_effort_on_a_command_and_a_task(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", THINKING_POLICY)
    try:
        command = sent(gateway, FAST)
        task = sent(gateway, THINKING)
    finally:
        gateway.close()

    assert command["reasoning"] == task["reasoning"] == {"effort": "low"}


def test_a_recovery_round_asks_the_same_model_to_think(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", SAME_MODEL_RECOVERY)
    try:
        ordinary = sent(gateway, FAST)
        gateway.dispatch.escalate(ESCALATION_MODEL)
        recovered = sent(gateway, FAST)
    finally:
        gateway.close()

    assert ordinary["model"] == recovered["model"] == DEFAULT_MODEL
    assert ordinary["reasoning"] == {"enabled": False}
    assert recovered["reasoning"] == {"effort": "low"}
    assert recovered["max_tokens"] > ordinary["max_tokens"]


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


def test_a_connected_account_without_a_saved_primary_plans_on_its_tier(tmp_path: Path) -> None:
    gateway = WireGateway("gemini", "gemini-3.1-flash-lite", Policy(), tmp_path / "usage.sqlite3")
    try:
        gateway.dispatch.tier = THINKING
        list(gateway.dispatch.plan("en", "do the thing", None, []))
    finally:
        gateway.close()

    assert json.loads(gateway.requests[-1].content)["model"] == "gemini-helium"


def test_a_connected_account_keeps_its_tier_model_on_a_picture_turn(tmp_path: Path) -> None:
    gateway = WireGateway("gemini", "gemini-3.1-flash-lite", Policy(), tmp_path / "usage.sqlite3")
    try:
        gateway.dispatch.tier = THINKING
        list(gateway.dispatch.plan("en", "do the thing", None, [], picture="data:image/jpeg;base64,AAAA"))
    finally:
        gateway.close()

    body = json.loads(gateway.requests[-1].content)
    assert body["model"] == "gemini-helium"
    assert isinstance(body["messages"][-1]["content"], list)


def test_a_request_tier_overrides_the_shared_default(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", PLAIN)
    try:
        gateway.dispatch.tier = THINKING
        list(gateway.dispatch.plan("en", "do the thing", None, [], tier=FAST))
    finally:
        gateway.close()

    assert json.loads(gateway.requests[-1].content)["model"] == DEFAULT_MODEL


def test_a_request_captures_the_shared_tier_when_it_is_planned(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", PLAIN)
    try:
        gateway.dispatch.tier = THINKING
        pending = gateway.dispatch.plan("en", "do the thing", None, [])
        gateway.dispatch.tier = FAST
        list(pending)
    finally:
        gateway.close()

    assert json.loads(gateway.requests[-1].content)["model"] == tier_model("key", THINKING)
