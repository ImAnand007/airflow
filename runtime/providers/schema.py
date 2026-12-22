from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum

WIRES = ("chat", "anthropic")
VISION_VALUES = ("true", "false", "unknown")
DEFAULT_LIMIT_FIELD = "max_tokens"
LIMIT_FIELDS = (DEFAULT_LIMIT_FIELD, "max_completion_tokens")


class Thinking(Enum):
    EFFORT = "effort"
    DISABLED = "disabled"
    BETWEEN_TOOLS = "between_tools"
    ADAPTIVE = "adaptive"
    BUDGET = "budget"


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
    takes_grammar: bool = False
    limit_field: str = DEFAULT_LIMIT_FIELD
    without_thought: Mapping[str, object] = field(default_factory=dict, hash=False)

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
    caches_unasked: bool = False
    thinking: Thinking = Thinking.EFFORT
    points_in_thousandths: bool = False

    def matches(self, model: str) -> bool:
        """Whether this model id, or its name without the publisher a server puts before it, is of the family."""
        lowered = model.lower()

        return lowered.startswith(self.prefix) or lowered.rpartition("/")[2].startswith(self.prefix)


@dataclass(frozen=True)
class Choice:
    vendor: Vendor
    model: str | None = None
