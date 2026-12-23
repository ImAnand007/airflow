from __future__ import annotations

from collections.abc import Iterator

from runtime.actions import Action
from runtime.snapshot import Snapshot


class RulesOnly:
    """Stands where the local selector would be when its weights are not on this Mac: it never decides."""

    cloud = False
    is_rules_only = True
    provider = "rules"
    model = "rules only"
    last = None

    def prime(self, snap: Snapshot | None) -> float:
        """Keep the screen read when speech starts, which rules and the planner use too."""
        return 0.0

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str]) -> Iterator[Action]:
        """Leave everything undone, so that it goes to the planner."""
        return iter(())
