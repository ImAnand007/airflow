from __future__ import annotations

from dataclasses import dataclass

WIRES = ("chat", "anthropic")
VISION_VALUES = ("true", "false", "unknown")


@dataclass(frozen=True)
class Vendor:
    name: str
    account: str
    base_url: str
    key_env: str | None
    cloud: bool
    default_model: str
    wire: str
    models_path: str
    vision: str
    silence_in_seconds: float | None = None

    @property
    def is_local(self) -> bool:
        """Whether the vendor is a server on this machine."""
        return not self.cloud

    @property
    def reads_endpoint_from_settings(self) -> bool:
        """Whether the user's settings supply the base URL."""
        return not self.base_url

    def is_named(self, name: str) -> bool:
        """Whether the name is this vendor's vendor name or account name."""
        return name in (self.name, self.account)


@dataclass(frozen=True)
class Quirk:
    prefix: str
    rejects_temperature: bool
    rejects_disabled_reasoning: bool
    minimum_max_tokens: int
    cache_system: bool = False

    def matches(self, model: str) -> bool:
        """Whether this model id starts with the family prefix."""
        return model.startswith(self.prefix)


@dataclass(frozen=True)
class Choice:
    vendor: Vendor
    model: str | None = None
