from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from ..actions import Action


@dataclass(frozen=True)
class GuideStep:
    number: int
    action: Action

    @property
    def label(self) -> str:
        """The short words drawn beside the shape, with the spaces tidied."""
        return " ".join((self.action.text or "").split())


def number_steps(actions: Iterable[Action]) -> list[GuideStep]:
    """Number the draw lines of one reply in order, one step each, starting at one."""
    return [GuideStep(number, action) for number, action in enumerate(_draws(actions), start=1)]


def _draws(actions: Iterable[Action]) -> list[Action]:
    return [action for action in actions if action.verb == "draw"]
