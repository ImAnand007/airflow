from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

API_ACCOUNTS = ("key", "gemini", "vercel")
ACCOUNTS = (*API_ACCOUNTS, "claude", "chatgpt")
FLASH = "gemini-3.5-flash"
GEMINI_3_5_FLASH_LITE = "gemini-3.5-flash-lite"
GEMINI_3_8_FLASH = "gemini-3.8-flash"
LITE = "gemini-3.1-flash-lite"
DEEPSEEK = "deepseek/deepseek-v4.1-flash-1214"
VISUAL_MODELS = (
    DEEPSEEK + ":nitro", DEEPSEEK, "google/" + FLASH, "google/" + GEMINI_3_5_FLASH_LITE,
    "google/" + GEMINI_3_8_FLASH, "openai/gpt-6.1-terra", "anthropic/claude-sonnet-5",
)
ROUTING_MODELS = (*VISUAL_MODELS, "deepseek/deepseek-v4-pro")
_REQUIRED = {"primary", "fallback", "profile", "model", "limit_cents", "alert_percent"}
MODELS = {
    "key": ROUTING_MODELS,
    "vercel": (
        "google/" + LITE, "google/" + GEMINI_3_5_FLASH_LITE, "google/" + GEMINI_3_8_FLASH, "google/" + FLASH,
    ),
    "gemini": (LITE, GEMINI_3_5_FLASH_LITE, GEMINI_3_8_FLASH, FLASH),
}
PROFILES = ("balanced", "fast", "precise")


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

    def selection(self, account: str) -> str | None:
        """Choose a supported model, leaving subscriptions under their own program's control."""
        if account != self.primary or account not in MODELS:
            return None
        if self.model:
            return self.model
        if self.profile == "precise":
            return "google/" + FLASH if account == "key" else MODELS[account][-1]
        if self.profile == "fast":
            return MODELS[account][0]
        return None


def read_policy(path: Path) -> Policy:
    """Refuse corrupt preferences instead of discarding the user's spending limit."""
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Policy()

    if not isinstance(settings, dict) or not _REQUIRED <= settings.keys() <= Policy.__annotations__.keys():
        raise ValueError("invalid intelligence preferences")

    policy = Policy(**settings)
    if policy.primary not in (*ACCOUNTS, "none") or policy.fallback not in (*ACCOUNTS, "none"):
        raise ValueError("invalid provider")
    if policy.model not in ("", *MODELS.get(policy.primary, ())) or policy.profile not in PROFILES:
        raise ValueError("invalid model")
    if type(policy.limit_cents) is not int or not 0 <= policy.limit_cents <= 100_000_000:
        raise ValueError("invalid monthly limit")
    if type(policy.alert_percent) is not int or policy.alert_percent not in (50, 75, 80, 90, 100):
        raise ValueError("invalid alert threshold")

    _validate_routes(policy)
    return policy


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
