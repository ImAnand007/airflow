from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ..providers import discovery, registry
from .catalog import MENU_ACCOUNTS, model_for_tier, model_strength as _model_strength, read_catalog
from .catalog import recommended_model as _recommended_model

API_ACCOUNTS = ("key", "gemini", "vercel")
ACCOUNTS = tuple(dict.fromkeys((*MENU_ACCOUNTS, *registry.accounts())))
FLASH = "gemini-3.5-flash"
GEMINI_3_5_FLASH_LITE = "gemini-3.5-flash-lite"
GEMINI_3_8_FLASH = "gemini-3.8-flash"
LITE = "gemini-3.1-flash-lite"
DEEPSEEK = "deepseek/deepseek-v4.1-flash-1214"
_CATALOG = read_catalog()
MODELS = {account: tuple(option.id for option in _CATALOG.get(account, ())) for account in ACCOUNTS}
ROUTING_MODELS = MODELS["key"]
VISUAL_MODELS = tuple(option.id for option in _CATALOG["key"] if option.vision)
_PICTURE_DECISIONS = {
    (account, option.id): option.vision
    for account, options in _CATALOG.items()
    for option in options
}
_REQUIRED = {"primary", "fallback", "profile", "model", "limit_cents", "alert_percent"}
PROFILES = ("balanced", "fast", "precise")


def known_models(account: str, folder: Path | str | None = None) -> tuple[str, ...]:
    """Every model the account may be set to: the menu's own, then today's discovered ones."""
    listed = MODELS.get(account, ())
    discovered = discovery.remembered(account, folder)

    return (*listed, *(model for model in discovered if model not in listed))


def tier_model(account: str, tier: str) -> str | None:
    """The catalog's recommended model for one tier of this account, or None when it has none."""
    return model_for_tier(_CATALOG, account, tier)


def account_for(provider: str) -> str:
    """The catalog account a planner provider plans for: its vendor's account, else its own name."""
    vendor = registry.vendor_for(provider)
    if vendor is not None:
        return vendor.account

    return provider


def recommended(account: str, recommendation: str) -> str | None:
    """The catalog's model carrying a recommendation label for this account, or None."""
    return _recommended_model(_CATALOG, account, recommendation)


def strength(account: str, model: str) -> int:
    """How strong the catalog says a model is, neutral when the account or model is unlisted."""
    return _model_strength(_CATALOG, account, model)


def supports_picture(account: str, model: str) -> bool:
    """Whether the account may be sent a picture for this model.

    A menu model answers with its own mark. Another model follows its vendor: true and unknown
    accept it (an unknown one learns from the first refusal), false never does.
    """
    decided = _PICTURE_DECISIONS.get((account, model))
    if decided is not None:
        return decided

    vendor = registry.vendor_for(account)

    return vendor is not None and vendor.vision != "false"


@dataclass(frozen=True)
class Policy:
    primary: str = "none"
    fallback: str = "none"
    profile: str = "balanced"
    model: str = ""
    limit_cents: int = 0
    alert_percent: int = 80
    complex_model: str = ""
    visual_model: str = ""
    recovery_model: str = ""
    reasoning: bool = False
    adaptive: bool = False
    allow_recovery: bool = True
    latency_routing: bool = False
    gemini_live: bool = False

    def backup(self, account: str) -> str | None:
        """Only honor consent for the exact pair that was saved."""
        if account == self.primary and self.fallback in ACCOUNTS and account != self.fallback:
            return self.fallback
        return None

    def selection(self, account: str, folder: Path | str | None = None) -> str | None:
        """Use explicit selections before resolving automatic API profiles."""
        if account != self.primary or account not in MODELS:
            return None

        supported = known_models(account, folder)
        if self.model:
            return self.model if self.model in supported else None

        if account not in API_ACCOUNTS:
            return None

        if self.profile in ("precise", "fast"):
            model = recommended(account, self.profile)
            return model if model in supported else None

        return None


def read_policy(path: Path, folder: Path | str | None = None) -> Policy:
    """Refuse corrupt preferences instead of discarding the user's spending limit.

    Args:
        path: The saved intelligence preferences.
        folder: Where the discovered model lists are cached; the policy's own folder when None.

    Raises:
        ValueError: When a field, an account or a model is not one this project knows.
    """
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Policy()

    if not isinstance(settings, dict) or not _REQUIRED <= settings.keys() <= Policy.__annotations__.keys():
        raise ValueError("invalid intelligence preferences")

    policy = Policy(**settings)
    if policy.primary not in (*ACCOUNTS, "none") or policy.fallback not in (*ACCOUNTS, "none"):
        raise ValueError("invalid provider")
    if policy.model and policy.model not in known_models(policy.primary, folder or path.parent):
        raise ValueError("invalid model")
    if policy.profile not in PROFILES:
        raise ValueError("invalid profile")
    if type(policy.limit_cents) is not int or not 0 <= policy.limit_cents <= 100_000_000:
        raise ValueError("invalid monthly limit")
    if type(policy.alert_percent) is not int or policy.alert_percent not in (50, 75, 80, 90, 100):
        raise ValueError("invalid alert threshold")

    _validate_routes(policy)
    return policy


def effective_policy(saved: Policy, account: str) -> Policy:
    """Apply a validated policy to the account about to run, keeping its budget limits."""
    if saved.primary == account:
        return saved

    return Policy(primary=account, profile=saved.profile, limit_cents=saved.limit_cents,
                  alert_percent=saved.alert_percent)


def _validate_routes(policy: Policy) -> None:
    if any(type(flag) is not bool for flag in
           (policy.reasoning, policy.adaptive, policy.allow_recovery, policy.latency_routing,
            policy.gemini_live)):
        raise ValueError("invalid routing options")

    if policy.gemini_live and (
        policy.primary != "gemini" or policy.model != "" or policy.fallback != "none" or policy.limit_cents != 0
    ):
        raise ValueError("gemini live requires gemini without model, fallback or limit")

    if policy.visual_model not in ("", *VISUAL_MODELS):
        raise ValueError("invalid visual model")

    if any(model not in ("", *ROUTING_MODELS) for model in (policy.complex_model, policy.recovery_model)):
        raise ValueError("invalid routing model")

    overrides = policy.complex_model or policy.visual_model or policy.recovery_model
    if policy.primary != "key" and (overrides or policy.reasoning or policy.adaptive
                                    or not policy.allow_recovery or policy.latency_routing):
        raise ValueError("routing requires OpenRouter")
