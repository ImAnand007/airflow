from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace

from ..actions import Action
from ..grounding import words
from ..snapshot import Element, Snapshot
from .controls import is_shown
from .sight import Sight

ITEM_KIND = "menuitem"
MARKS = frozenset("►▸▶❯›⯈")          # what a menu draws after the name of an item that opens another one
SHORTEST_LIKE = 3                  # characters two forms of one word share: "row" and "rows", "fila" and "filas"
LONGEST_ENDING = 2


def leads_on(item: Element) -> bool:
    """Whether the name of a menu item ends in the mark of one that opens another menu."""
    return item.label.strip()[-1:] in MARKS


def is_within_reach(step: Action, screen: Snapshot) -> bool:
    """Whether an item named after its menu opened is there, or in one that an item marked as such opens."""
    return is_shown(step, screen) or find_opener(step, screen, leads_on) is not None


def find_opener(step: Action, screen: Snapshot, announces: Callable[[Element], bool]) -> Element | None:
    """The item of the open menu that opens the one where a named item most likely is, None when that is not clear.

    Args:
        step: The line that names an item the open menu does not have.
        screen: The read with the open menu.
        announces: Whether an app says that an item opens another menu.
    """
    if step.kind != ITEM_KIND or not screen.context_menu or is_shown(step, screen):
        return None

    wanted, items = _terms(step.label), _items(screen)
    scores = [_shared(wanted, _terms(item.label)) for item in items]
    best = max(scores, default=0)
    if not best or scores.count(best) > 1:
        return None

    item = items[scores.index(best)]

    return item if item.enabled and (leads_on(item) or announces(item)) else None


@dataclass
class Unfolding:
    sight: Sight
    step: Action
    lang: str

    def run(self, opener: Element) -> Action | None:
        """Open the menu of an item and give the line the name its item has there, None when no single one fits.

        What the opened menu brings up is not the effect of the last step.
        """
        sight, known = self.sight, {item.label for item in _items(self.sight.screen)}
        sight.stop_if_asked()
        if not sight.performer.executor.run(Action("press", target=opener.id), sight.screen, self.lang).ok:
            return None

        sight.before, sight.has_moved = None, False
        sight.settle()
        found = _named(self.step, [item for item in _items(sight.screen) if item.label not in known])

        return found and replace(self.step, label=found.label)


def _named(step: Action, items: list[Element]) -> Element | None:
    """The only item with every word of a name; one word alone has to be all of it."""
    wanted = _terms(step.label)
    fitting = [item for item in items if _shared(wanted, _terms(item.label)) == len(wanted)
               and (len(wanted) > 1 or len(_terms(item.label)) == 1)]

    return fitting[0] if len(fitting) == 1 else None


def _items(screen: Snapshot) -> list[Element]:
    return [element for element in screen.elements if element.kind == ITEM_KIND]


def _terms(label: str) -> list[str]:
    """The words of a name, without the single letters a menu adds for the keyboard."""
    return [word for word in dict.fromkeys(words(label).split()) if len(word) > 1 or word.isdigit()]


def _shared(wanted: Iterable[str], found: Iterable[str]) -> int:
    found = tuple(found)

    return sum(any(_is_alike(word, other) for other in found) for word in wanted)


def _is_alike(word: str, other: str) -> bool:
    shorter, longer = sorted((word, other), key=len)

    return word == other or (len(shorter) >= SHORTEST_LIKE and longer.startswith(shorter)
                             and len(longer) - len(shorter) <= LONGEST_ENDING)
