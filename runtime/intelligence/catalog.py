from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

CATALOG_PATH = Path(__file__).resolve().parents[2] / "data" / "model_menu.json"
MENU_ACCOUNTS = ("key", "vercel", "gemini", "chatgpt", "claude")
RECOMMENDATIONS = frozenset({"", "fast", "balanced", "precise"})
FAST = "fast"
THINKING = "thinking"
# A task and a command both act live: both take the account's fast model, and the balanced one is
# only the stuck-task recovery, so a task never switches to a slower model by itself.
TIER_RECOMMENDATIONS = {FAST: "fast", THINKING: "fast"}
# How much capability a catalog recommendation stands for, so a recovery model is never a downgrade.
RECOMMENDATION_STRENGTH = {"fast": 0, "": 1, "balanced": 2, "precise": 3}
UNRANKED_STRENGTH = 1
_ENTRY_FIELDS = frozenset({"id", "name", "recommendation", "vision"})
_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]*\Z")
_UNSAFE_NAME_CHARACTERS = frozenset('<>"\'`$\\|;&{}[]*?!=')


@dataclass(frozen=True)
class ModelOption:
    id: str
    name: str
    recommendation: str
    vision: bool


def read_catalog(path: Path = CATALOG_PATH) -> dict[str, tuple[ModelOption, ...]]:
    """Load and strictly validate the model menu from a JSON file."""
    payload = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_reject_duplicate_keys)
    return parse_catalog(payload)


def parse_catalog(payload: object) -> dict[str, tuple[ModelOption, ...]]:
    """Validate decoded model menu data and return options per account."""
    if not isinstance(payload, dict) or set(payload) != set(MENU_ACCOUNTS):
        raise ValueError("model menu must contain exactly the account keys")

    return {account: _parse_account(account, payload[account]) for account in MENU_ACCOUNTS}


def model_for_tier(catalog: dict[str, tuple[ModelOption, ...]], account: str, tier: str) -> str | None:
    """The account's catalog model for a tier, chosen by its recommendation, or None.

    Args:
        catalog: Options per account, as returned by read_catalog.
        account: Account whose catalog is searched.
        tier: A tier named by TIER_RECOMMENDATIONS.

    Returns:
        The model id carrying the tier's recommendation, or None when the account or tier has none.
    """
    recommendation = TIER_RECOMMENDATIONS.get(tier)
    if recommendation is None:
        return None

    return recommended_model(catalog, account, recommendation)


def recommended_model(catalog: dict[str, tuple[ModelOption, ...]], account: str,
                      recommendation: str) -> str | None:
    """The account's model carrying a recommendation label, or None when it has none.

    Args:
        catalog: Options per account, as returned by read_catalog.
        account: Account whose catalog is searched.
        recommendation: One of RECOMMENDATIONS, for example "precise".

    Returns:
        The first model id carrying the label, or None when the account or label has none.
    """
    return next((option.id for option in catalog.get(account, ())
                 if option.recommendation == recommendation), None)


def model_strength(catalog: dict[str, tuple[ModelOption, ...]], account: str, model: str) -> int:
    """How strong the catalog says a model is, neutral when the account or model is unlisted.

    Args:
        catalog: Options per account, as returned by read_catalog.
        account: Account whose catalog is searched.
        model: Model id to rank.

    Returns:
        The recommendation's strength, or UNRANKED_STRENGTH for a model the catalog does not list.
    """
    option = next((option for option in catalog.get(account, ()) if option.id == model), None)
    if option is None:
        return UNRANKED_STRENGTH

    return RECOMMENDATION_STRENGTH[option.recommendation]


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    decoded: dict[str, object] = {}
    for key, value in pairs:
        if key in decoded:
            raise ValueError("model menu has duplicate JSON keys")
        decoded[key] = value
    return decoded


def _parse_account(account: str, raw: object) -> tuple[ModelOption, ...]:
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"model menu account {account!r} must be a non-empty array")

    options: list[ModelOption] = []
    seen_ids: set[str] = set()
    for entry in raw:
        option = _parse_option(entry)
        if option.id in seen_ids:
            raise ValueError(f"duplicate model id {option.id!r} for {account!r}")

        seen_ids.add(option.id)
        options.append(option)

    return tuple(options)


def _parse_option(raw: object) -> ModelOption:
    if not isinstance(raw, dict) or set(raw) != _ENTRY_FIELDS:
        raise ValueError("model menu entries must have exactly id, name, recommendation and vision")

    model_id = _parse_id(raw["id"])
    name = _parse_name(raw["name"])
    recommendation = _parse_recommendation(raw["recommendation"])
    vision = raw["vision"]
    if type(vision) is not bool:
        raise ValueError("model vision must be a boolean")

    return ModelOption(model_id, name, recommendation, vision)


def is_valid_model_id(raw: object) -> bool:
    """Whether a value is a model id this project accepts from a file or a vendor."""
    return isinstance(raw, str) and bool(_ID_PATTERN.fullmatch(raw)) and ".." not in raw


def _parse_id(raw: object) -> str:
    if not is_valid_model_id(raw):
        raise ValueError(f"invalid model id {raw!r}")

    return raw


def _parse_name(raw: object) -> str:
    if not isinstance(raw, str) or not raw or raw != raw.strip() or raw.startswith("-"):
        raise ValueError(f"invalid model name {raw!r}")

    if any(not character.isprintable() or character in _UNSAFE_NAME_CHARACTERS for character in raw):
        raise ValueError(f"invalid model name {raw!r}")

    return raw


def _parse_recommendation(raw: object) -> str:
    if not isinstance(raw, str) or raw not in RECOMMENDATIONS:
        raise ValueError(f"invalid model recommendation {raw!r}")

    return raw
