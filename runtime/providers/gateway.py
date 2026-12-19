from __future__ import annotations

from collections.abc import Callable

from .. import secrets
from ..planner import PROVIDERS, BrainError, ChatBrain


class GatewayProvider:
    def __init__(self, name: str, stored: Callable[[str], bool] = secrets.stored) -> None:
        if name not in ("gemini", "vercel"):
            raise BrainError("unknown gateway")
        self.name = name
        self._stored = stored

    def usable(self) -> bool:
        """Only a key stored for this gateway makes it available."""
        return self._stored(PROVIDERS[self.name]["key_env"])

    def brain(self) -> ChatBrain:
        """Create the explicitly selected gateway's chat client."""
        return ChatBrain(self.name)

    def warm(self) -> None:
        """Let the planner handle connection warm-up."""
        return None
