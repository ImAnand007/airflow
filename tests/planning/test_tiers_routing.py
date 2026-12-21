from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from runtime import longtask
from runtime.escalation import ESCALATION_MODEL
from runtime.intelligence.catalog import FAST, THINKING, model_for_tier, read_catalog
from runtime.intelligence.policy import MENU_ACCOUNTS, MODELS, Policy, recommended, tier_model
from runtime.intelligence.routing import Routing, is_lengthened
from tests.planning.test_adaptive import DEFAULT_MODEL, REQUEST

MODEL = DEFAULT_MODEL


def routing(tmp_path: Path, policy: Policy, primary: str = MODEL) -> Routing:
    return Routing(policy, tmp_path / "usage", primary)


def test_a_command_takes_the_accounts_fast_recommendation(tmp_path: Path) -> None:
    route = routing(tmp_path, Policy(primary="key")).choose(REQUEST, None, FAST)

    assert route.tier == FAST and route.model == tier_model("key", FAST)
    assert not route.reasoning


def test_a_task_takes_the_accounts_fast_recommendation_without_reasoning(tmp_path: Path) -> None:
    route = routing(tmp_path, Policy(primary="key")).choose(REQUEST, None, THINKING)

    assert route.tier == THINKING and route.model == tier_model("key", FAST)
    assert not route.reasoning


def test_an_explicit_model_wins_for_both_tiers(tmp_path: Path) -> None:
    pinned = "google/gemini-3.5-flash"
    routing = Routing(Policy(primary="key", model=pinned), tmp_path / "usage", pinned)

    for tier in (FAST, THINKING):
        route = routing.choose(REQUEST, None, tier)
        assert route.model == pinned and route.tier == tier
        assert not route.reasoning


def test_a_priority_command_and_a_task_take_the_same_fast_model(tmp_path: Path) -> None:
    routing = Routing(Policy(primary="key", profile="fast"), tmp_path / "usage", MODELS["key"][0])

    command = routing.choose(REQUEST, None, FAST)
    task = routing.choose(REQUEST, None, THINKING)

    assert command.model == task.model == tier_model("key", FAST) == MODELS["key"][0]
    assert not command.reasoning and not task.reasoning


def test_a_policy_that_asks_for_reasoning_gets_it_on_every_route(tmp_path: Path) -> None:
    policy = Policy(primary="key", reasoning=True)

    assert routing(tmp_path, policy).choose(REQUEST, None, FAST).reasoning
    assert routing(tmp_path, policy).choose(REQUEST, None, THINKING).reasoning


def test_a_visual_route_still_reports_the_run_tier(tmp_path: Path) -> None:
    policy = Policy(primary="key", visual_model="google/gemini-3.5-flash")

    route = routing(tmp_path, policy).choose(replace(REQUEST, picture="data:image/jpeg;base64,AA"), None, THINKING)

    assert route.category == "visual" and route.model == policy.visual_model
    assert route.tier == THINKING


def test_a_lengthened_run_is_recognized_from_the_history() -> None:
    assert not is_lengthened([])
    assert not is_lengthened(["press #1"])

    assert is_lengthened([longtask.LENGTHENED.format(rounds=40)])


def test_every_menu_account_recommends_a_model_for_each_tier() -> None:
    catalog = read_catalog()

    for account in MENU_ACCOUNTS:
        assert tier_model(account, FAST) == model_for_tier(catalog, account, FAST)
        assert tier_model(account, THINKING) == model_for_tier(catalog, account, THINKING)
        assert tier_model(account, FAST) is not None and tier_model(account, THINKING) is not None


def test_both_tiers_come_from_the_fast_recommendation_label() -> None:
    catalog = read_catalog()

    for account in MENU_ACCOUNTS:
        recommendations = {option.recommendation: option.id for option in catalog[account]}
        assert tier_model(account, FAST) == recommendations["fast"]
        assert tier_model(account, THINKING) == recommendations["fast"]


def test_an_unknown_tier_has_no_catalog_model() -> None:
    assert model_for_tier(read_catalog(), "key", "balanced") is None
    assert tier_model("key", "other") is None


def test_a_recovery_model_on_the_task_model_is_still_a_recovery_round(tmp_path: Path) -> None:
    policy = Policy(primary="key", recovery_model=MODELS["key"][0])

    route = routing(tmp_path, policy).choose(REQUEST, ESCALATION_MODEL, THINKING)

    assert route.category == "recovery" and route.model == tier_model("key", THINKING)
    assert route.reasoning


def test_a_recovery_round_on_the_same_model_asks_it_to_think(tmp_path: Path) -> None:
    policy = Policy(primary="key", recovery_model=tier_model("key", THINKING))

    route = routing(tmp_path, policy).choose(REQUEST, ESCALATION_MODEL, THINKING)

    assert route.category == "recovery" and route.model == tier_model("key", THINKING)
    assert route.reasoning


def test_a_stuck_task_recovers_on_the_accounts_balanced_recommendation(tmp_path: Path) -> None:
    route = routing(tmp_path, Policy(primary="key")).choose(REQUEST, ESCALATION_MODEL, THINKING)

    assert route.category == "recovery" and route.model == ESCALATION_MODEL
    assert route.model == recommended("key", "balanced") != tier_model("key", THINKING)
    assert route.reasoning


def test_a_text_only_recovery_model_is_not_sent_a_picture(tmp_path: Path) -> None:
    policy = Policy(primary="key", visual_model="anthropic/claude-sonnet-5",
                    recovery_model="deepseek/deepseek-v4-pro")

    route = routing(tmp_path, policy).choose(
        replace(REQUEST, picture="data:image/jpeg;base64,AA"), ESCALATION_MODEL, FAST)

    assert route.category == "visual" and route.model == policy.visual_model


def test_a_recovery_model_that_reads_pictures_applies_on_a_picture_turn(tmp_path: Path) -> None:
    policy = Policy(primary="key", visual_model="anthropic/claude-sonnet-5",
                    recovery_model="openai/gpt-6.1-terra")

    route = routing(tmp_path, policy).choose(
        replace(REQUEST, picture="data:image/jpeg;base64,AA"), ESCALATION_MODEL, FAST)

    assert route.category == "recovery" and route.model == policy.recovery_model
