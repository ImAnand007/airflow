from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import cache
from typing import TYPE_CHECKING

from .. import safety
from ..actions import Action
from ..browserread import is_browser_bundle
from ..grounding import words
from ..lang import WORD_PATTERN, available, document, fold
from ..longtask import signature
from ..pack import _content
from ..phrases import PhraseIndex
from ..settling import settle_until_stable, waits_for
from ..snapshot import Element, Snapshot
from . import controls

if TYPE_CHECKING:
    from ..executor import Executor

MAX_VISITS = 12
# No visit starts after this, so that settling the last one and going back still end within 20 s.
LAST_VISIT_IN_SECONDS = 16.0
WAITS = waits_for({"poll_s": 0.05, "settle_quiet_s": 0.2}, 1.5)
TAB_BUTTON = "AXTabButton"          # the subrole that tells a tab of a tab group from an ordinary radio button

_TOKEN = re.compile(WORD_PATTERN)


def asks_to_learn(text: str, lang: str) -> bool:
    """Whether the whole sentence, fillers aside, asks to learn the app in front."""
    said = _content(_words(text), _phrases(lang, "fast", "fillers"), articles=())

    return said in _phrases(lang, "world", "learn")


def explore(executor: Executor, look: Callable[[], Snapshot], pump: Callable[[float], None],
            stopped: Callable[[], bool], app: str, *, lang: str = "en",
            clock: Callable[[], float] = time.monotonic) -> dict[str, tuple[str, ...]]:
    """Visit the tabs of the app in front and return the line that opens each with the controls it brought up.

    The tab that was open is opened again. Empty when no tab can be visited and left again.
    """
    home = look()
    tabs = _tabs(home)
    open_tabs = [tab for tab in tabs if tab.selected]
    can_return = bool(open_tabs) and all(_can_press(tab, home) for tab in open_tabs)
    if stopped() or not _is_in(home, app) or not can_return or _hold_documents(open_tabs, home):
        return {}

    tour = _Tour(executor, look, pump, stopped, app, lang, clock, home, home)
    tour.visit_all([tab for tab in tabs if not tab.selected and _can_press(tab, home)][:MAX_VISITS])
    for tab in open_tabs:
        tour.visit(tab)

    return tour.effects


@dataclass
class _Tour:
    executor: Executor
    look: Callable[[], Snapshot]
    pump: Callable[[float], None]
    stopped: Callable[[], bool]
    app: str
    lang: str
    clock: Callable[[], float]
    home: Snapshot                           # the screen it started on
    here: Snapshot                           # the last read
    effects: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def visit_all(self, tabs: list[Element]) -> None:
        """Open each tab while there is time and the same window stays in front."""
        deadline = self.clock() + LAST_VISIT_IN_SECONDS
        for tab in tabs:
            if self.clock() >= deadline or not self._is_at_home():
                return
            self.visit(tab)

    def visit(self, tab: Element) -> None:
        """Open a tab of the first screen, if the app is still in front, and keep what that brought up."""
        line = controls.named(_press(tab), self.home)
        before, found = self.here, self._found(line)
        if found is None or found.selected or self.stopped() or safety.classify(_press(found), before, found):
            return

        self.executor.run(_press(found), before, self.lang)
        _, after = settle_until_stable(self.look, signature(before), WAITS,
                                       clock=self.clock, pump=self.pump, stopped=self.stopped)
        self.here = after or before
        opened, appeared = self._found(line), _lasting_news(before, self.here)
        if opened is not None and opened.selected and appeared and self._is_at_home():
            self.effects[line.line()] = appeared

    def _found(self, line: Action) -> Element | None:
        press = controls.resolve(line, self.here) if _is_in(self.here, self.app) else None
        return self.here.get(press.target) if press else None

    def _is_at_home(self) -> bool:
        return not self.stopped() and _place(self.here) == _place(self.home)


def _tabs(snapshot: Snapshot) -> list[Element]:
    return [element for element in snapshot.elements
            if not element.offscreen
            and (element.kind == "tab" or element.kind == "radio" and element.subrole == TAB_BUTTON)]


def _lasting_news(before: Snapshot, after: Snapshot) -> tuple[str, ...]:
    lasting = [element for element in after.elements if element.kind not in controls.CONTENT_KINDS]
    return controls.appeared(before, replace(after, elements=lasting))


def _press(tab: Element) -> Action:
    return Action("press", target=tab.id)


def _can_press(tab: Element, snapshot: Snapshot) -> bool:
    return controls.named(_press(tab), snapshot) is not None and safety.classify(_press(tab), snapshot, tab) is None


def _hold_documents(open_tabs: list[Element], snapshot: Snapshot) -> bool:
    """Whether these tabs are the user's pages or files and not places of the app: the window is named after one."""
    # One word in common is enough: a tab may cut its title or add its state to it.
    title = set(words(snapshot.window).split())
    is_browser = is_browser_bundle((snapshot.app or {}).get("bundle_id"))
    return is_browser or any(title & set(words(tab.label).split()) for tab in open_tabs)


def _is_in(snapshot: Snapshot, app: str) -> bool:
    return bool(app) and (snapshot.app or {}).get("bundle_id") == app


def _place(snapshot: Snapshot) -> tuple[object, ...]:
    app, binding = snapshot.app or {}, snapshot.binding
    return app.get("bundle_id"), app.get("pid"), snapshot.dialog, binding.window if binding else None


def _words(text: str) -> list[str]:
    return [fold(token) for token in _TOKEN.findall(text)]


@cache
def _phrases(lang: str, block: str, name: str) -> PhraseIndex:
    pack = document(lang) if lang in available() else {}
    listed = (pack.get(block) or {}).get(name) or []
    return PhraseIndex(sorted((tuple(_words(str(phrase))) for phrase in listed), key=len, reverse=True))
