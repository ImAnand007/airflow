from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import json
import pytest

from runtime.intelligence.catalog import FAST, THINKING
from runtime.intelligence.policy import VISUAL_MODELS, Policy, tier_model
from runtime.intelligence.routing import Routing
from tests.planning.test_adaptive import DEFAULT_MODEL, REQUEST, Gateway

PICTURE = "data:image/jpeg;base64,AAAA"
AUTOMATIC = Policy(primary="key", profile="balanced")
PICTURED = replace(REQUEST, picture=PICTURE)
LOOK_MODEL = "google/gemini-4-neon"
ACTIVITY = "play chess"


def routing(tmp_path: Path, policy: Policy) -> Routing:
    return Routing(policy, tmp_path / "usage", DEFAULT_MODEL)


def test_a_task_with_a_picture_stays_on_the_task_model(tmp_path: Path) -> None:
    route = routing(tmp_path, AUTOMATIC).choose(PICTURED, None, THINKING)

    assert route.model == tier_model("key", THINKING) == DEFAULT_MODEL
    assert route.model in VISUAL_MODELS and not route.reasoning and route.tier == THINKING


def test_a_command_with_a_picture_stays_on_the_primary_model(tmp_path: Path) -> None:
    route = routing(tmp_path, AUTOMATIC).choose(PICTURED, None, FAST)

    assert route.model == DEFAULT_MODEL and route.tier == FAST


def test_learned_outcomes_never_move_a_task_down_to_the_primary_model(tmp_path: Path) -> None:
    adaptive = replace(AUTOMATIC, adaptive=True)

    route = routing(tmp_path, adaptive).choose(PICTURED, None, THINKING)

    assert route.model == tier_model("key", THINKING)


def test_the_picture_model_the_user_chose_wins_for_a_task(tmp_path: Path) -> None:
    chosen = next(model for model in VISUAL_MODELS if model not in (DEFAULT_MODEL, tier_model("key", THINKING)))

    route = routing(tmp_path, replace(AUTOMATIC, visual_model=chosen)).choose(PICTURED, None, THINKING)

    assert route.model == chosen


def test_a_configured_picture_model_wins_on_a_pictured_activity(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREEFALL_LOOK_MODEL", LOOK_MODEL)
    gateway = Gateway(tmp_path / "usage", Policy(primary="key"))
    try:
        gateway.dispatch.tier = THINKING
        list(gateway.dispatch.plan("en", ACTIVITY, None, [], picture=PICTURE))
    finally:
        gateway.close()

    assert json.loads(gateway.requests[-1].content)["model"] == LOOK_MODEL
