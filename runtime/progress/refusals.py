from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache

from .. import lang
from ..actions import Action
from ..items.names import shared_name
from ..quoting import quote_field
from ..snapshot import Snapshot
from .leads import Lead
from .stagnation import EDITABLE_KINDS
from .unfilled import WRITING_VERBS

FEWEST_REFUSALS = 2
MOST_REFUSED = 4
MOST_REFUSAL_CHARACTERS = 120     # a longer text is one of the page that uses the same words
NAME_CHARACTERS = 50
REFUSED = "The page refused {names} ({reason}), and it will refuse them again. The next line must look for another one"
IN_A_SECTION = (
    ": one shown here that it did not refuse or, when there is none, one in a section never opened: {sections}.")


class Refusals:
    def __init__(self) -> None:
        self._reason = ""
        self._count = 0
        self._refused: dict[str, None] = {}
        self._chosen = self._pressed = self._asked_for = ""
        self._has_written = False
        self._texts: Sequence[str] = ()
        self._ways_out: set[str] = set()

    def observe(self, snapshot: Snapshot, *, is_after_step: bool, is_new_place: bool) -> None:
        """Remember what was asked for when a step stays where it was and only adds a text that refuses it.

        Args:
            snapshot: The read.
            is_after_step: Whether a step ran since the read before.
            is_new_place: Whether the task never saw this place: another choice passed, unless a step only left the
                screen that refuses.
        """
        before, self._texts = self._texts, snapshot.texts
        has_stayed = is_after_step and set(before) <= set(snapshot.texts)
        reason = next((text for text in snapshot.texts if text not in before and _is_refusal(text)), "") if has_stayed else ""
        if not reason and is_new_place and (self._chosen or self._reason not in before):
            self._count = min(self._count, FEWEST_REFUSALS - 1)
        if not reason or not self._asked_for:
            return

        self._reason, self._count = reason, self._count + 1
        self._refused[self._asked_for] = None
        self._chosen = self._pressed = self._asked_for = ""

    def add(self, action: Action, snapshot: Snapshot | None) -> None:
        """Remember what a step chose: the last control pressed that the next press leaves on the screen.

        A press right after a text was written sends that text: what is refused then is no control.
        """
        self._chosen = self._asked_for = ""
        self._has_written = self._has_written or action.verb in WRITING_VERBS
        element = snapshot.get(action.target) if snapshot is not None and action.target is not None else None
        if element is None or action.verb != "press" or element.kind in EDITABLE_KINDS:
            return

        name = shared_name(element.label)
        if name in self._ways_out:
            self._count = 0
        is_still_shown = any(shared_name(other.label) == self._pressed for other in snapshot.elements)
        self._chosen = self._pressed if is_still_shown and self._pressed != name else ""
        self._asked_for = self._chosen or ("" if self._has_written else name)
        self._pressed, self._has_written = name, False

    @property
    def is_told(self) -> bool:
        """Whether the page refused twice and no other section was opened since."""
        return self._count >= FEWEST_REFUSALS

    def notes(self, sections: Sequence[Lead]) -> list[str]:
        """What the planner has to be told of what the page refused, and where another one may be found.

        Args:
            sections: The unopened controls that lead to the other parts of what is open.
        """
        self._ways_out = {lead.label for lead in sections}
        names = " and ".join(f'"{quote_field(name, NAME_CHARACTERS)}"' for name in list(self._refused)[-MOST_REFUSED:])
        told = REFUSED.format(names=names, reason=f'"{quote_field(self._reason)}"')
        listed = "; ".join(dict.fromkeys(lead.told(has_id=False, sees_content=False) for lead in sections))

        return [told + (IN_A_SECTION.format(sections=listed) if listed else ".")]


def _is_refusal(text: str) -> bool:
    folded = f" {lang.fold(text)} "

    return len(text) <= MOST_REFUSAL_CHARACTERS and any(f" {phrase}" in folded for phrase in _phrases())


@lru_cache(maxsize=1)
def _phrases() -> tuple[str, ...]:
    """What refuses in every language: a page is not always in the one of the request."""
    return tuple(lang.fold(phrase) for code in lang.available() for phrase in lang.document(code).get("refused_choices") or ())
