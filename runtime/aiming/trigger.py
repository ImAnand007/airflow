from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

KEYS_THAT_MAY_LET_GO = ("up", "space", "enter", "down")
KEYS_THAT_TURN = frozenset(("left", "right"))


@dataclass
class Trigger:
    """Which key lets go what is held. It may also go by itself now and then, so one time that it went proves little."""

    _sent: str = field(default="", init=False)          # since it was last aimed
    _latest: str = field(default="", init=False)
    _went: Counter[str] = field(default_factory=Counter, init=False)
    _stayed: Counter[str] = field(default_factory=Counter, init=False)

    @property
    def key(self) -> str:
        """The key to send next: one that always did it, the last one first, then one not tried yet, then the best of them."""
        proven = [key for key in (self._latest, *KEYS_THAT_MAY_LET_GO) if self.has_worked(key) and not self._stayed[key]]
        if proven:
            return proven[0]

        untried = (key for key in KEYS_THAT_MAY_LET_GO if not (self._went[key] or self._stayed[key]))

        return next(untried, None) or max(KEYS_THAT_MAY_LET_GO, key=self._share_that_went)

    def has_worked(self, key: str) -> bool:
        """Whether what was held went right after this key at least once."""
        return self._went[key] > 0

    def was_sent(self, combo: str) -> None:
        """Take in a key that went out after something was aimed."""
        if combo not in KEYS_THAT_TURN:
            self._sent = combo

    def came_to(self, *, is_still_held: bool) -> None:
        """Take in whether what was held went after the last key."""
        sent, self._sent = self._sent, ""
        if sent:
            self._latest = sent
            (self._stayed if is_still_held else self._went)[sent] += 1

    def _share_that_went(self, key: str) -> float:
        return self._went[key] / (self._went[key] + self._stayed[key])
