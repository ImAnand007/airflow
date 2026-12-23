from __future__ import annotations

NITRO_SUFFIX = ":nitro"
MAXIMUM_REMEMBERED_MODELS = 256


class ReasoningMemory:
    def __init__(self, capacity: int = MAXIMUM_REMEMBERED_MODELS) -> None:
        self.capacity = capacity
        self._keys: dict[tuple[str, str], None] = {}

    def rejects(self, provider: str, model: str) -> bool:
        """Whether this model was seen refusing a request that disabled reasoning."""
        return self._key(provider, model) in self._keys

    def remember(self, provider: str, model: str) -> None:
        """Record the model, dropping the oldest entry once the memory is full."""
        self._keys[self._key(provider, model)] = None
        while len(self._keys) > self.capacity:
            self._keys.pop(next(iter(self._keys)))

    @staticmethod
    def _key(provider: str, model: str) -> tuple[str, str]:
        return provider, model.removesuffix(NITRO_SUFFIX)


REASONING_MEMORY = ReasoningMemory()
