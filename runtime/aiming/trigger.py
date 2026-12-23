from __future__ import annotations

from dataclasses import dataclass, field

KEYS_THAT_MAY_LET_GO = ("up", "space", "enter", "down")
KEYS_THAT_TURN = frozenset(("left", "right"))


@dataclass
class Trigger:
    """Which key lets go what is held: the one that worked, or the next one worth a try."""

    _worked: str = field(default="", init=False)
    _sent: str = field(default="", init=False)          # since it was last aimed
    _failed: list[str] = field(default_factory=list, init=False)

    @property
    def key(self) -> str:
        """The key to send next."""
        untried = (key for key in KEYS_THAT_MAY_LET_GO if key not in self._failed)

        return self._worked or next(untried, KEYS_THAT_MAY_LET_GO[0])

    def was_sent(self, combo: str) -> None:
        """Take in a key that went out after something was aimed."""
        if combo not in KEYS_THAT_TURN:
            self._sent = combo

    def came_to(self, *, is_still_held: bool) -> None:
        """Take in whether the last key let it go. One that worked before only came too soon."""
        sent, self._sent = self._sent, ""
        if sent and not is_still_held:
            self._worked = sent
        elif sent and sent != self._worked:
            self._failed.append(sent)
