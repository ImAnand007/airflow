from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from ..providers import registry

_COMMAND_PROVIDERS = frozenset({"rules", "local", "cloud"})
_SPEECH_PROVIDERS = frozenset({"local"})
_EXTRA_MODEL_PROVIDERS = frozenset({"local", "claude", "chatgpt"})
_REGISTRY_PROVIDERS = frozenset(
    name for vendor in registry.vendors() for name in (vendor.name, vendor.account)
)
_KIND_PROVIDERS = {
    "command": _COMMAND_PROVIDERS,
    "model": _REGISTRY_PROVIDERS | _EXTRA_MODEL_PROVIDERS,
    "speech": _SPEECH_PROVIDERS,
}
_OUTCOMES = frozenset({"ok", "error", "cancelled", "interrupted", "quota", "auth"})


@dataclass(frozen=True)
class Event:
    kind: str
    provider: str
    model: str = ""
    duration_ms: float | None = None
    first_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_tokens: int | None = None
    reasoning_tokens: int | None = None
    cost_usd: float | None = None
    images: int = 0
    actions: int = 0
    audio_seconds: float | None = None
    outcome: str = "ok"
    first_line_ms: float | None = None

    def __post_init__(self) -> None:
        """Reject values outside the shared usage contract."""
        _validate_identity(self.kind, self.provider, self.model, self.outcome)
        _validate_non_negative_integer("images", self.images)
        _validate_non_negative_integer("actions", self.actions)
        _validate_optional_real("duration_ms", self.duration_ms)
        _validate_optional_real("first_ms", self.first_ms)
        _validate_optional_real("first_line_ms", self.first_line_ms)
        _validate_optional_real("cost_usd", self.cost_usd)
        _validate_optional_real("audio_seconds", self.audio_seconds)
        _validate_optional_token_count("input_tokens", self.input_tokens)
        _validate_optional_token_count("output_tokens", self.output_tokens)
        _validate_optional_token_count("cached_tokens", self.cached_tokens)
        _validate_optional_token_count("reasoning_tokens", self.reasoning_tokens)


def _validate_identity(kind: str, provider: str, model: str, outcome: str) -> None:
    if not isinstance(kind, str) or kind not in _KIND_PROVIDERS:
        raise ValueError(f"unknown event kind: {kind!r}")

    if not isinstance(provider, str) or provider not in _KIND_PROVIDERS[kind]:
        raise ValueError(f"provider {provider!r} is not allowed for kind {kind!r}")

    if not isinstance(model, str):
        raise ValueError("model must be a string")

    if kind == "command" and model:
        raise ValueError("command events must not name a model")

    if not isinstance(outcome, str) or outcome not in _OUTCOMES:
        raise ValueError(f"unknown event outcome: {outcome!r}")


def _validate_non_negative_integer(name: str, value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")


def _validate_optional_token_count(name: str, value: int | None) -> None:
    if value is None:
        return

    _validate_non_negative_integer(name, value)


def _validate_optional_real(name: str, value: float | None) -> None:
    if value is None:
        return

    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value < 0:
        raise ValueError(f"{name} must be a non-negative finite number or None")
