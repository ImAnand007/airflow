from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

import pytest

from runtime.intelligence.catalog import ModelOption, parse_catalog, read_catalog
from runtime.intelligence.policy import (
    ACCOUNTS,
    DEEPSEEK,
    FLASH,
    GEMINI_3_5_FLASH_LITE,
    GEMINI_3_8_FLASH,
    LITE,
    MENU_ACCOUNTS,
    MODELS,
    ROUTING_MODELS,
    VISUAL_MODELS,
    Policy,
    read_policy,
    supports_picture,
)
from runtime.intelligence.ranking import preferred
from runtime.metrics import Event, Store

ACCOUNT_NAMES = ("key", "vercel", "gemini", "chatgpt", "claude")


def _option(model_id: str = "model-a", **changes: object) -> dict[str, object]:
    option: dict[str, object] = {
        "id": model_id, "name": "Model A", "recommendation": "", "vision": True,
    }
    option.update(changes)
    return option


def _menu(**changes: object) -> dict[str, object]:
    menu: dict[str, object] = {
        account: [_option(f"{account}/default")]
        for account in ACCOUNT_NAMES
    }
    menu.update(changes)
    return menu


def _write_catalog(path: Path, payload: object) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _record_history(path: Path, provider: str, entries: tuple[tuple[str, float], ...]) -> None:
    store = Store(path)
    for _ in range(6):
        for model, latency in entries:
            store.record(Event("model", provider, model, first_ms=latency, cost_usd=0.01))


def test_valid_catalog_preserves_account_and_model_order(tmp_path: Path) -> None:
    payload = _menu(key=[_option("first"), _option("second", name="Second", recommendation="fast", vision=False)])
    catalog = read_catalog(_write_catalog(tmp_path / "menu.json", payload))

    assert list(catalog) == list(ACCOUNT_NAMES)
    assert catalog["key"] == (
        ModelOption("first", "Model A", "", True),
        ModelOption("second", "Second", "fast", False),
    )


@pytest.mark.parametrize("payload", [[], "menu", None])
def test_non_object_catalog_is_rejected(payload: object) -> None:
    with pytest.raises(ValueError):
        parse_catalog(payload)


def test_exact_account_keys_are_required() -> None:
    missing = _menu()
    missing.pop("claude")

    with pytest.raises(ValueError):
        parse_catalog(missing)

    with pytest.raises(ValueError):
        parse_catalog({**_menu(), "extra": []})


@pytest.mark.parametrize("raw", [[], ["not-an-object"], {"id": "a"}])
def test_account_must_be_a_nonempty_option_array(raw: object) -> None:
    with pytest.raises(ValueError):
        parse_catalog(_menu(key=raw))


@pytest.mark.parametrize("entry", [
    {"id": "a", "name": "A", "recommendation": "", "vision": True, "extra": 1},
    {"id": "a", "name": "A", "recommendation": ""},
    {"name": "A", "recommendation": "", "vision": True},
])
def test_entries_require_exact_fields(entry: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        parse_catalog(_menu(key=[entry]))


@pytest.mark.parametrize(("field", "raw"), [
    ("id", 7), ("id", ""), ("name", None), ("name", ""), ("recommendation", 1),
    ("recommendation", "fastest"), ("vision", 1), ("vision", "true"),
])
def test_option_fields_are_strictly_typed(field: str, raw: object) -> None:
    with pytest.raises(ValueError):
        parse_catalog(_menu(key=[_option(**{field: raw})]))


@pytest.mark.parametrize("model_id", [
    "-model", "--model", "bad model", "bad;model", "bad/model?", "bad\nmodel", "a..b", "/absolute",
])
def test_flag_like_and_unsafe_ids_are_rejected(model_id: str) -> None:
    with pytest.raises(ValueError):
        parse_catalog(_menu(key=[_option(model_id)]))


@pytest.mark.parametrize("name", ["-Model", "--model", "padded ", "bad\nname", "<script>", 'quote"', "a; b"])
def test_flag_like_and_unsafe_names_are_rejected(name: str) -> None:
    with pytest.raises(ValueError):
        parse_catalog(_menu(key=[_option(name=name)]))


def test_duplicate_ids_are_rejected_within_an_account() -> None:
    with pytest.raises(ValueError):
        parse_catalog(_menu(key=[_option("same"), _option("same")]))


def test_the_same_id_may_appear_in_different_accounts() -> None:
    catalog = parse_catalog(_menu(key=[_option("shared")], vercel=[_option("shared")]))

    assert catalog["key"][0].id == catalog["vercel"][0].id


def test_read_catalog_rejects_duplicate_json_keys(tmp_path: Path) -> None:
    path = tmp_path / "menu.json"
    path.write_text('{"key": [], "key": []}', encoding="utf-8")

    with pytest.raises(ValueError):
        read_catalog(path)


def test_read_catalog_fails_closed_when_the_file_is_missing(tmp_path: Path) -> None:
    with pytest.raises(OSError):
        read_catalog(tmp_path / "missing.json")


def test_policy_exports_the_canonical_catalog_for_every_account() -> None:
    catalog = read_catalog()

    assert set(catalog) == set(MENU_ACCOUNTS)
    assert set(MODELS) == set(ACCOUNTS)
    assert set(MENU_ACCOUNTS) <= set(ACCOUNTS)
    for account in ACCOUNTS:
        ids = MODELS[account]
        expected = tuple(option.id for option in catalog[account]) if account in catalog else ()
        assert ids == expected
        assert len(set(ids)) == len(ids)


def test_canonical_defaults_and_visual_routing_are_preserved() -> None:
    catalog = read_catalog()

    assert MODELS["key"][:7] == (
        DEEPSEEK + ":nitro", DEEPSEEK, "google/" + FLASH, "google/" + GEMINI_3_5_FLASH_LITE,
        "google/" + GEMINI_3_8_FLASH, "openai/gpt-6.1-terra", "anthropic/claude-sonnet-5",
    )
    assert ROUTING_MODELS == MODELS["key"]
    assert ROUTING_MODELS[-1] == "deepseek/deepseek-v4-pro"
    assert VISUAL_MODELS == tuple(option.id for option in catalog["key"] if option.vision)
    assert "deepseek/deepseek-v4-pro" not in VISUAL_MODELS
    assert MODELS["vercel"][0] == "google/" + LITE
    assert MODELS["vercel"][-1] == "google/" + FLASH
    assert MODELS["gemini"][0] == LITE
    assert MODELS["gemini"][-1] == FLASH


def test_each_account_recommends_one_fast_balanced_and_precise_model() -> None:
    catalog = read_catalog()

    for account in ACCOUNT_NAMES:
        counts = Counter(option.recommendation for option in catalog[account])
        assert (counts["fast"], counts["balanced"], counts["precise"]) == (1, 1, 1)


def test_supports_picture_matches_each_catalog_entry() -> None:
    for account, options in read_catalog().items():
        for option in options:
            assert supports_picture(account, option.id) is option.vision


def test_text_only_menu_models_and_unknown_accounts_do_not_support_pictures() -> None:
    assert supports_picture("key", "deepseek/deepseek-v4-pro") is False
    assert supports_picture("vercel", "deepseek/deepseek-v4-pro") is False
    assert supports_picture("vercel", "google/" + FLASH) is True
    assert supports_picture("key", "unknown/model") is True
    assert supports_picture("unknown", "google/" + FLASH) is False


def test_models_outside_the_menu_follow_their_vendors_answer_about_pictures() -> None:
    assert supports_picture("gemini", "gemini-not-in-the-menu") is True
    assert supports_picture("anthropic", "claude-opus-5-5") is True
    assert supports_picture("groq", "some-model") is True
    assert supports_picture("local", "local") is True


@pytest.mark.parametrize("account", ["claude", "chatgpt"])
@pytest.mark.parametrize("profile", ["balanced", "fast", "precise"])
def test_subscriptions_never_auto_select_a_model(account: str, profile: str) -> None:
    assert Policy(primary=account, profile=profile).selection(account) is None


@pytest.mark.parametrize(("account", "model"), [
    ("key", "google/" + FLASH), ("vercel", "google/" + LITE), ("gemini", LITE),
    ("claude", "sonnet"), ("claude", "haiku"), ("claude", "opus"), ("chatgpt", "gpt-6.1-terra"),
])
def test_selection_honors_validated_explicit_models(account: str, model: str) -> None:
    assert Policy(primary=account, model=model).selection(account) == model


@pytest.mark.parametrize(("account", "model"), [
    ("key", "sonnet"), ("claude", "gpt-6.1-terra"), ("chatgpt", "google/" + FLASH),
])
def test_selection_refuses_an_explicit_model_outside_the_account_catalog(account: str, model: str) -> None:
    assert Policy(primary=account, model=model).selection(account) is None


@pytest.mark.parametrize(("account", "model"), [("claude", "sonnet"), ("chatgpt", "gpt-6.1-terra")])
def test_subscription_explicit_models_round_trip(tmp_path: Path, account: str, model: str) -> None:
    path = tmp_path / "intelligence.json"
    policy = Policy(primary=account, model=model)
    path.write_text(json.dumps(asdict(policy)))

    assert read_policy(path) == policy


def test_vercel_automatic_ranking_stays_in_the_google_family(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    google = [model for model in MODELS["vercel"] if model.startswith("google/")]
    cross_vendor = next(model for model in MODELS["vercel"] if not model.startswith("google/"))
    _record_history(path, "vercel", ((google[0], 200), (google[1], 120), (cross_vendor, 20)))

    assert preferred(path, "vercel", Policy(primary="vercel")) == google[1]


def test_vercel_automatic_ranking_never_picks_only_a_faster_cross_vendor_model(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    google = [model for model in MODELS["vercel"] if model.startswith("google/")]
    cross_vendor = next(model for model in MODELS["vercel"] if not model.startswith("google/"))
    _record_history(path, "vercel", ((google[0], 200), (cross_vendor, 20)))

    assert preferred(path, "vercel", Policy(primary="vercel")) is None


def test_ranking_ignores_history_recorded_under_another_provider(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    google = [model for model in MODELS["vercel"] if model.startswith("google/")]
    _record_history(path, "openrouter", ((google[0], 200), (google[1], 100)))

    assert preferred(path, "vercel", Policy(primary="vercel")) is None


def test_ranking_does_not_run_for_another_primary_account(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    google = [model for model in MODELS["vercel"] if model.startswith("google/")]
    _record_history(path, "vercel", ((google[0], 200), (google[1], 100)))

    assert preferred(path, "vercel", Policy(primary="key")) is None


def test_ranking_ignores_image_request_history(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    store = Store(path)
    google = [model for model in MODELS["vercel"] if model.startswith("google/")]
    for _ in range(6):
        store.record(Event("model", "vercel", google[0], first_ms=200, cost_usd=0.01))
        store.record(Event("model", "vercel", google[1], first_ms=100, cost_usd=0.01, images=1))

    assert preferred(path, "vercel", Policy(primary="vercel")) is None


@pytest.mark.parametrize("account", ["claude", "chatgpt"])
def test_ranking_never_auto_selects_subscription_cli_models(tmp_path: Path, account: str) -> None:
    path = tmp_path / "usage.sqlite3"
    first, second = MODELS[account][0], MODELS[account][1]
    _record_history(path, account, ((first, 200), (second, 100)))

    assert preferred(path, account, Policy(primary=account)) is None


def test_ranking_returns_the_explicit_subscription_model(tmp_path: Path) -> None:
    assert preferred(tmp_path / "usage.sqlite3", "claude", Policy(primary="claude", model="sonnet")) == "sonnet"
