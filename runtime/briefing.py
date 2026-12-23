from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache

from . import watchadvice
from .browserread import is_browser_bundle
from .jottings import Jottings
from .lang import all_packs, fold
from .leftset import LeftSet
from .longtask import WAITED
from .progress.answered import SAID
from .progress.cycles import CYCLE
from .progress.messages import CHANGES, NO_EFFECT, REJECTED, UNKNOWN
from .relevance import named_controls, named_menu
from .result import FAILED
from .snapshot import Element, Snapshot

LONG_TASK = "long   ->"
LOOKS_ONLY = ("look   ->", "wait   ->", LONG_TASK, SAID)
OVERTAKEN = CHANGES | {NO_EFFECT, UNKNOWN}      # what the change that arrived later makes out of date
WAITED_ONCE = WAITED.format(n=1)
TURNS_WITH_MENUS = 2          # in a row in one app; the menu bar is often the longest part of a turn
TROUBLE = (NO_EFFECT, UNKNOWN, REJECTED, CYCLE.partition("{")[0], f"-> {FAILED}")
BAR_KINDS = frozenset({"button", "icon", "menubutton", "popup", "textfield"})      # a tab tells what is open, so it stays


@dataclass
class Briefing:
    request: str = ""
    app: str = ""
    turns: int = 0
    left: LeftSet = field(default_factory=LeftSet)
    jottings: Jottings = field(default_factory=Jottings)
    browser: str = ""
    pages: int = 0
    bar: frozenset[str] = frozenset()       # the controls of that browser that its first pages were told with

    def seen(self, snapshot: Snapshot) -> Snapshot:
        """Take in a read between two planner turns and give it back."""
        self.left.see(snapshot)

        return snapshot

    def notes(self, snapshot: Snapshot) -> list[str]:
        """What earlier places were left holding and what the planner wrote down, on the turn planned on this read."""
        self.left.see(snapshot)

        return self.left.notes() + self.jottings.notes()

    def screen(self, snapshot: Snapshot, history: list[str], notes: Sequence[str] = ()) -> Snapshot:
        """The screen a planner is told, without the menu bar once it was listed and the steps in that app work.

        Another app than on the turn before or a last step with no effect lists it again; an item the request names
        stays listed. With a page in front, a turn that is told what to do in its wait is told all of the browser.

        Args:
            snapshot: The screen the turn is planned on.
            history: What ran before it.
            notes: What the planner is told on the turn besides the screen.
        """
        app = str((snapshot.app or {}).get("bundle_id") or "")
        if is_browser_bundle(app) and any(element.in_web for element in snapshot.elements):
            self.app, self.turns = app, 0
            page = self._page(snapshot, app, history)
            return snapshot if watchadvice.hint(notes) else page

        is_going_well = app == self.app and _last_word(history) in CHANGES
        self.app, self.turns = app, self.turns + 1 if is_going_well else 1
        if self.turns <= TURNS_WITH_MENUS:
            return snapshot

        named = named_menu(snapshot, self.request)
        return replace(snapshot, elements=[element for element in snapshot.elements
                                           if element.kind != "menu" or element.id in named])

    def _page(self, snapshot: Snapshot, app: str, history: list[str]) -> Snapshot:
        """The page in front, without the menus and the bar of its browser once they were listed.

        The planner goes to an address, back or to another tab with lines of its own, and has none to load the page
        again, so that button stays. After a step that came to nothing, and with a dialog or a menu open, everything
        is listed.
        """
        if app != self.browser:
            self.browser, self.pages, self.bar = app, 0, frozenset()

        self.pages += 1
        if self.pages <= TURNS_WITH_MENUS:
            self.bar |= {element.named() for element in snapshot.elements if _is_in_the_bar(element)}
            return snapshot
        if snapshot.dialog or snapshot.context_menu or _came_to_nothing(_last_word(history)):
            return snapshot

        known = [element for element in snapshot.elements if self._is_known(element)]
        left_out = {element.id for element in known} - named_controls(known, self.request)
        return replace(snapshot, elements=[element for element in snapshot.elements if element.id not in left_out])

    def _is_known(self, element: Element) -> bool:
        if element.kind == "menu" and not element.in_web:
            return True

        return _is_in_the_bar(element) and element.named() in self.bar and not _loads_the_page_again(element)


@lru_cache(maxsize=1)
def _names_of_reload() -> tuple[str, ...]:
    """What the button is called, in all the packs: a browser may be in another language than the one that is spoken."""
    return tuple(fold(name) for pack in all_packs() for name in pack.fast.get("reload_controls", ()))


def _loads_the_page_again(element: Element) -> bool:
    label = fold(element.label)

    return any(name in label for name in _names_of_reload())


def _is_in_the_bar(element: Element) -> bool:
    is_native = not element.in_web and not element.seen
    return is_native and element.kind in BAR_KINDS and not element.focused


def _came_to_nothing(word: str) -> bool:
    return any(mark in word for mark in TROUBLE)


def _last_word(history: list[str]) -> str:
    return next((line for line in reversed(history) if not line.startswith(LOOKS_ONLY)), "")


def told(history: list[str]) -> list[str]:
    """What ran, with the word that the screen changed only after the last step: the screen itself shows the rest.

    A wait right after a step that worked is not told as fruitless, unless the task waits for somebody else.
    """
    awaits_others = any(line.startswith(LONG_TASK) for line in history)
    lines: list[str] = []
    for step in _steps(history):
        changed = any(line in CHANGES for line in step)
        is_answered = changed and not awaits_others
        lines += ["wait" if is_answered and line == WAITED_ONCE else line
                  for line in step if not changed or line not in OVERTAKEN]

    return lines + history[-1:] if history and history[-1] in CHANGES else lines


def _steps(history: list[str]) -> list[list[str]]:
    """The history cut at each action, with the remarks that came after it."""
    steps: list[list[str]] = []
    for line in history:
        if steps and (line in OVERTAKEN or line.startswith(LOOKS_ONLY)):
            steps[-1].append(line)
        else:
            steps.append([line])

    return steps
