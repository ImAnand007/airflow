from __future__ import annotations

from typing import Callable

from .. import secrets
from ..planner import BrainError, ChatBrain
from .base import Brain

KEY = "OPENROUTER_API_KEY"


class OpenRouterProvider:
    name = "key"

    def __init__(self, key: str = KEY, stored: Callable[[str], bool] = secrets.stored,
                 build: Callable[[], Brain] | None = None):
        self._key = key
        self._stored = stored
        self._build = build or _chat_brain

    def usable(self) -> bool:
        """Whether a key for this provider is in Freefall's own stored entry."""
        return bool(self._stored(self._key))

    def brain(self) -> Brain:
        """The chat brain over the stored key, exactly as runtime/cloud.py built it before."""
        try:
            return self._build()
        except BrainError as error:
            raise BrainError(f"no key for the {self.name} planner ({error})") from error

    def warm(self) -> None:
        """The chat brain opens its connection on the first request; nothing to start here."""
        return None


def _chat_brain() -> ChatBrain:
    return ChatBrain("openrouter")
