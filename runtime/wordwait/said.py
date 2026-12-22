from __future__ import annotations

from dataclasses import dataclass

from ..sightings import APPEARED, changes, wording
from ..snapshot import Element, Snapshot
from .enums import Mode
from .words import AwaitedWords

MENU_KIND = "menu"


@dataclass(frozen=True)
class Said:
    texts: frozenset[str]            # what the window says, the names of its controls too
    enabled: frozenset[str]          # the names of the controls that can be used

    @classmethod
    def by(cls, snapshot: Snapshot) -> Said:
        """What one read of the window says. What a field holds is no text of it."""
        shown = [element for element in snapshot.elements if _is_shown(element)]

        return cls(frozenset((*(snapshot.whole_texts or snapshot.texts), *(element.label for element in shown))) - {""},
                   frozenset(element.label for element in shown if element.enabled) - {""})

    def with_words(self, words: AwaitedWords, mode: Mode) -> list[str]:
        """The texts that have all the words, in the same order on every read."""
        return sorted(text for text in (self.enabled if mode is Mode.ENABLED else self.texts) if words.are_in(text))

    def came_since(self, before: Said) -> list[str]:
        """What it says that an earlier read did not, but for the figures that go on changing."""
        return _of_one_kind(changes(before.texts, self.texts), is_new=True) or _of_one_kind(
            changes(before.enabled, self.enabled), is_new=True)

    def went_since(self, before: Said) -> list[str]:
        """What an earlier read said and this one does not."""
        return _of_one_kind(changes(before.texts, self.texts), is_new=False)


def are_new(texts: list[str], before: list[str], words: AwaitedWords) -> list[str]:
    """The texts with the words that are not one of before with another figure, unless a figure is what is awaited."""
    if words.has_figures:
        return [text for text in texts if text not in before]

    known = {wording(text) for text in before}

    return [text for text in texts if wording(text) not in known]


def _of_one_kind(changed: list[tuple[str, str]], *, is_new: bool) -> list[str]:
    return [text for change, text in changed if (change == APPEARED) is is_new]


def _is_shown(element: Element) -> bool:
    return not (element.offscreen or element.secure or element.seen or element.kind == MENU_KIND)
