from __future__ import annotations

from .errors import BrainError
from .intelligence import policy

_PROVIDER_ACCOUNTS = {
    "openrouter": "key",
    "vercel": "vercel",
    "gemini": "gemini",
}
_TEMPERATURE_FREE_PROVIDERS = frozenset(("openrouter", "vercel"))
_TEMPERATURE_FREE_MODEL_PREFIXES = ("openai/gpt-6", "anthropic/claude-")
_NITRO_SUFFIX = ":nitro"


def picture_model(provider: str, selected_model: str | None, model: str) -> str:
    """Validate both the primary and the effective picture model before any reservation."""
    _require_vision(provider, model)
    if provider != "openrouter":
        return model

    from . import look

    effective = selected_model or look.model() or model
    if effective != model:
        _require_vision(provider, effective)
    return effective


def _require_vision(provider: str, model: str) -> None:
    account = _PROVIDER_ACCOUNTS.get(provider)
    if account is None:
        return

    models = policy.MODELS[account]
    candidate = model if model in models else model.removesuffix(_NITRO_SUFFIX)
    if candidate in models and not policy.supports_picture(account, candidate):
        raise BrainError("The selected model does not accept images")


def is_temperature_supported(provider: str, model: str, is_built_in_endpoint: bool = True) -> bool:
    """Whether a request should include the temperature field."""
    if not is_built_in_endpoint or provider not in _TEMPERATURE_FREE_PROVIDERS:
        return True

    return not model.startswith(_TEMPERATURE_FREE_MODEL_PREFIXES)
