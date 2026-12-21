from __future__ import annotations

import json
import time
from dataclasses import asdict
from pathlib import Path

import pytest

from runtime.intelligence import policy
from runtime.intelligence.policy import Policy
from runtime.providers import discovery, registry


def write_listing(folder: Path, account: str, models: list[str], age_in_seconds: float = 0.0) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    entry = {account: {"at": time.time() - age_in_seconds, "models": models}}
    (folder / discovery.CACHE_FILE).write_text(json.dumps(entry), encoding="utf-8")


def write_policy(folder: Path, saved: Policy) -> Path:
    path = folder / "intelligence.json"
    path.write_text(json.dumps(asdict(saved)), encoding="utf-8")

    return path


def test_every_vendor_account_and_the_two_programs_are_valid_accounts() -> None:
    assert set(registry.accounts()) <= set(policy.ACCOUNTS)
    assert {"claude", "chatgpt"} <= set(policy.ACCOUNTS)


@pytest.mark.parametrize("account", registry.accounts() + ("claude", "chatgpt"))
def test_a_vendor_account_is_accepted_as_primary_or_fallback(tmp_path: Path, account: str) -> None:
    saved = Policy(primary=account, fallback="none")

    assert policy.read_policy(write_policy(tmp_path, saved)) == saved
    assert policy.read_policy(write_policy(tmp_path, Policy(primary="none", fallback=account))) == Policy(
        primary="none", fallback=account)


def test_a_model_discovered_today_is_accepted_for_its_account(tmp_path: Path) -> None:
    write_listing(tmp_path, "groq", ["llama-3.3-70b"])
    saved = Policy(primary="groq", model="llama-3.3-70b")

    assert policy.read_policy(write_policy(tmp_path, saved)) == saved


def test_a_model_outside_both_the_menu_and_the_listing_is_refused(tmp_path: Path) -> None:
    write_listing(tmp_path, "groq", ["llama-3.3-70b"])
    path = write_policy(tmp_path, Policy(primary="groq", model="some-other-model"))

    with pytest.raises(ValueError):
        policy.read_policy(path)


def test_a_listing_from_yesterday_does_not_make_a_model_valid(tmp_path: Path) -> None:
    write_listing(tmp_path, "groq", ["llama-3.3-70b"], age_in_seconds=discovery.CACHE_SECONDS + 1)
    path = write_policy(tmp_path, Policy(primary="groq", model="llama-3.3-70b"))

    with pytest.raises(ValueError):
        policy.read_policy(path)


def test_a_menu_account_still_accepts_its_own_menu_models(tmp_path: Path) -> None:
    saved = Policy(primary="gemini", model="gemini-3.8-flash")

    assert policy.read_policy(write_policy(tmp_path, saved)) == saved


def test_selection_returns_the_discovered_model_of_a_vendor_account(tmp_path: Path) -> None:
    write_listing(tmp_path, "groq", ["llama-3.3-70b"])
    saved = Policy(primary="groq", model="llama-3.3-70b")

    assert saved.selection("groq", tmp_path) == "llama-3.3-70b"
    assert Policy(primary="groq", model="unknown").selection("groq", tmp_path) is None


def test_known_models_lists_the_menu_then_the_discovered_ids(tmp_path: Path) -> None:
    write_listing(tmp_path, "gemini", ["gemini-new", policy.MODELS["gemini"][0]])

    known = policy.known_models("gemini", tmp_path)

    assert known[:len(policy.MODELS["gemini"])] == policy.MODELS["gemini"]
    assert known[-1] == "gemini-new"


def test_a_stale_policy_for_another_primary_is_ignored_for_an_explicit_account(tmp_path: Path) -> None:
    stale = Policy(primary="key", fallback="gemini", complex_model=policy.ROUTING_MODELS[0],
                   visual_model=policy.VISUAL_MODELS[0], recovery_model=policy.ROUTING_MODELS[0],
                   reasoning=True, adaptive=True, latency_routing=True, limit_cents=100)
    path = write_policy(tmp_path, stale)

    assert policy.read_policy(path, account="ollama:Qwen3:30B-Instruct") == Policy()


def test_a_stale_policy_whose_old_model_is_no_longer_known_does_not_block_an_explicit_account(
    tmp_path: Path,
) -> None:
    path = write_policy(tmp_path, Policy(primary="groq", model="model-from-yesterday"))

    with pytest.raises(ValueError):
        policy.read_policy(path)
    assert policy.read_policy(path, account="ollama:Qwen3:30B-Instruct") == Policy()
