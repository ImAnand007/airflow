from __future__ import annotations

from .places import without_figures

PLACE_CHARACTERS = 60
PRESS = "press "
FIRST_PLACE = "the first screen"


class Returns:
    def __init__(self) -> None:
        """Notice when a step brings back a part of an app that the task has seen: what it said there is soon needed again."""
        self._opened: set[str] = set()
        self._latest = ""

    def observe(self, step: str, *, has_moved_place: bool, is_known: bool) -> None:
        """Take in a read after a step.

        Args:
            step: How the last step reads, empty when it has no name.
            has_moved_place: Whether the read shows another place than the one before.
            is_known: Whether that place showed the same words before; one with something new in it does not.
        """
        if not has_moved_place:
            return

        control = without_figures(step.removeprefix(PRESS))
        is_back = is_known or bool(control) and control in self._opened
        self._opened.add(control)
        self._latest = (step.removeprefix(PRESS)[:PLACE_CHARACTERS] or FIRST_PLACE) if is_back else ""

    def take(self) -> str:
        """The step that brought a known place back, once; an empty text for a place that is new to the task."""
        latest, self._latest = self._latest, ""

        return latest
