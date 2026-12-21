from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from .. import safety
from ..actions import Action
from ..browserread import is_browser_bundle
from ..grounding import words
from ..longtask import signature
from ..pack import _content
from ..settling import settle_until_stable, waits_for
from ..snapshot import Element, Snapshot
from ..surface import SURFACE_KIND
from . import controls
from .phrasing import phrases, spoken
from .privacy import FILE_NAME, is_content, mentions

if TYPE_CHECKING:
    from ..executor import Executor

MAX_VISITS = 12
# No visit starts after this, so that settling the last one and going back still end within 20 s.
LAST_VISIT_IN_SECONDS = 16.0
WAITS = waits_for({"poll_s": 0.05, "settle_quiet_s": 0.2}, 1.5)
DOCUMENT_KINDS = frozenset(("textarea", SURFACE_KIND))      # what a window shows a document in
TAB_BUTTON = "AXTabButton"          # the subrole that tells a tab of a tab group from an ordinary radio button


def asks_to_learn(text: str, lang: str) -> bool:
    """Whether the whole sentence, fillers aside, asks to learn the app in front."""
    said = _content([word.folded for word in spoken(text)], phrases(lang, "fast", "fillers"), articles=())

    return said in phrases(lang, "world", "learn")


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
    if stopped() or not _is_in(home, app) or not can_return or _hold_documents(tabs, home):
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
    lasting = [element for element in after.elements if element.kind not in controls.CONTENT_KINDS
               and not is_content(element.label) and not mentions(element.label, ())]

    return controls.appeared(before, replace(after, elements=lasting))


def _press(tab: Element) -> Action:
    return Action("press", target=tab.id)


def _can_press(tab: Element, snapshot: Snapshot) -> bool:
    return controls.named(_press(tab), snapshot) is not None and safety.classify(_press(tab), snapshot, tab) is None


def _hold_documents(tabs: list[Element], snapshot: Snapshot) -> bool:
    """Whether these tabs are the user's pages or files and not places of the app.

    A window named after its open tab proves nothing by itself, settings do that too: it also has to show
    something to write or draw in.
    """
    if is_browser_bundle((snapshot.app or {}).get("bundle_id")) or any(FILE_NAME.search(tab.label) for tab in tabs):
        return True
    if snapshot.binding is not None and snapshot.binding.url and not all(tab.in_web for tab in tabs):
        return True                          # tabs around a page are pages; the tabs of a page are its own

    # One word in common is enough: a tab may cut its title or add its state to it.
    title = set(words(snapshot.window).split())
    is_named_after = any(title & set(words(tab.label).split()) for tab in tabs if tab.selected)

    return is_named_after and any(element.kind in DOCUMENT_KINDS for element in snapshot.elements)


def _is_in(snapshot: Snapshot, app: str) -> bool:
    return bool(app) and (snapshot.app or {}).get("bundle_id") == app


def _place(snapshot: Snapshot) -> tuple[object, ...]:
    app, binding = snapshot.app or {}, snapshot.binding
    return app.get("bundle_id"), app.get("pid"), snapshot.dialog, binding.window if binding else None
