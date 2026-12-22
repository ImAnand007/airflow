from __future__ import annotations

from pathlib import Path

import pytest

from runtime.clicktrail import PICTURE_NOTE
from runtime.escalation import ESCALATION_MODEL
from runtime.intelligence.catalog import FAST, THINKING
from runtime.intelligence.native import native_model
from runtime.intelligence.policy import MENU_ACCOUNTS, Policy, recommended, tier_model
from runtime.intelligence.request import Request
from runtime.intelligence.routing import Routing
from runtime.moving import telling

ACTIVITY = "play chess"
TASK = "do the thing"
COMMAND = "press the button"
PICTURE = "data:image/jpeg;base64,AAAA"


def routing(tmp_path: Path, policy: Policy, account: str | None = None) -> Routing:
    return Routing(policy, tmp_path / "usage", recommended(policy.primary, "fast") or "", account)


def request(text: str, **extra: object) -> Request:
    return Request("en", text, None, [], None, **extra)


def test_an_activity_plans_on_the_accounts_balanced_recommendation_with_low_reasoning(tmp_path: Path) -> None:
    route = routing(tmp_path, Policy(primary="key")).choose(request(ACTIVITY), None, THINKING)

    assert route.model == recommended("key", "balanced") != tier_model("key", FAST)
    assert route.reasoning


@pytest.mark.parametrize("account", MENU_ACCOUNTS)
def test_every_account_plans_an_activity_on_its_balanced_recommendation(tmp_path: Path, account: str) -> None:
    route = routing(tmp_path, Policy(primary=account), account).choose(request(ACTIVITY), None, THINKING)

    assert route.model == native_model(account, recommended(account, "balanced") or "")
    assert route.reasoning


def test_an_activity_keeps_the_balanced_model_on_a_picture_turn(tmp_path: Path) -> None:
    route = routing(tmp_path, Policy(primary="key")).choose(request(ACTIVITY, picture=PICTURE), None, THINKING)

    assert route.model == recommended("key", "balanced") and route.reasoning


def test_an_activity_on_a_window_that_moves_by_itself_takes_the_model_that_answers_first(tmp_path: Path) -> None:
    note = f"{PICTURE_NOTE} #1. {telling.MOVES}"
    moving = Request("en", ACTIVITY, None, [], [note], picture=PICTURE)
    route = routing(tmp_path, Policy(primary="key")).choose(moving, None, THINKING)

    assert route.model == tier_model("key", FAST) and not route.reasoning


def test_a_one_shot_task_keeps_the_fast_recommendation(tmp_path: Path) -> None:
    route = routing(tmp_path, Policy(primary="key")).choose(request(TASK), None, THINKING)

    assert route.model == tier_model("key", FAST) and not route.reasoning


def test_an_activity_does_not_take_the_complex_route(tmp_path: Path) -> None:
    route = routing(tmp_path, Policy(primary="key", reasoning=True)).choose(request(ACTIVITY), None, THINKING)

    assert route.category == "" and route.model == recommended("key", "balanced") and route.reasoning


def test_a_complex_model_pinned_for_a_task_wins_for_an_activity(tmp_path: Path) -> None:
    complex_model = "openai/gpt-6.1-terra"
    policy = Policy(primary="key", complex_model=complex_model)

    route = routing(tmp_path, policy).choose(request(ACTIVITY), None, THINKING)

    assert route.category == "complex" and route.model == complex_model


def test_a_command_keeps_the_fast_recommendation(tmp_path: Path) -> None:
    route = routing(tmp_path, Policy(primary="key")).choose(request(COMMAND), None, FAST)

    assert route.model == tier_model("key", FAST) and not route.reasoning


def test_a_pinned_model_wins_for_an_activity(tmp_path: Path) -> None:
    pinned = "google/gemini-3.5-flash"
    policy = Policy(primary="key", model=pinned)

    route = Routing(policy, tmp_path / "usage", pinned).choose(request(ACTIVITY), None, THINKING)

    assert route.model == pinned and not route.reasoning


# An activity already plans on the account's balanced recommendation with low reasoning, so the
# stuck-task rescue has nothing to add unless it is stronger than that model.
def test_an_activity_never_downgrades_to_a_weaker_recovery_model(tmp_path: Path) -> None:
    policy = Policy(primary="key", recovery_model=tier_model("key", FAST))

    route = routing(tmp_path, policy).choose(request(ACTIVITY), ESCALATION_MODEL, THINKING)

    assert route.model == recommended("key", "balanced")
    assert route.category != "recovery"


def test_an_activity_does_not_enter_the_rescue_on_its_own_model(tmp_path: Path) -> None:
    route = routing(tmp_path, Policy(primary="key")).choose(request(ACTIVITY), ESCALATION_MODEL, THINKING)

    assert route.model == recommended("key", "balanced")
    assert route.category == ""


def test_an_activity_takes_a_stronger_recovery_model(tmp_path: Path) -> None:
    stronger = recommended("key", "precise")

    route = routing(tmp_path, Policy(primary="key")).choose(request(ACTIVITY), stronger, THINKING)

    assert route.model == stronger and route.category == "recovery"
