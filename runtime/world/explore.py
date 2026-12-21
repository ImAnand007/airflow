from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from .. import safety
from ..actions import Action
from ..longtask import signature
from ..pack import _content
from ..settling import settle_until_stable, waits_for
from ..snapshot import Element, Snapshot
from . import controls
from .navigation import Level, level_of, press
from .parameters import is_named_by_content
from .phrasing import phrases, spoken
from .privacy import is_content, mentions

if TYPE_CHECKING:
    from ..executor import Executor

MAX_VISITS = 12
MAX_LEVELS = 2                      # the places of the first screen, and those that one of them brings up
# No visit starts after this, so that settling the last one and going back level by level still end within 20 s.
LAST_VISIT_IN_SECONDS = 14.0
WAITS = waits_for({"poll_s": 0.05, "settle_quiet_s": 0.2}, 1.5)


def asks_to_learn(text: str, lang: str) -> bool:
    """Whether the whole sentence, fillers aside, asks to learn the app in front."""
    said = _content([word.folded for word in spoken(text)], phrases(lang, "fast", "fillers"), articles=())

    return said in phrases(lang, "world", "learn")


def explore(executor: Executor, look: Callable[[], Snapshot], pump: Callable[[float], None],
            stopped: Callable[[], bool], app: str, *, lang: str = "en",
            clock: Callable[[], float] = time.monotonic) -> dict[str, tuple[str, ...]]:
    """Visit the tabs and the sidebar of the app in front, and the tabs inside each, and return the line that opens
    each with the controls it brought up.

    What was open is opened again. Empty when no place can be visited and left again.
    """
    home = look()
    if stopped() or not _is_in(home, app):
        return {}

    tour = _Tour(executor, look, pump, stopped, app, lang, clock, home, home, clock() + LAST_VISIT_IN_SECONDS)
    tour.walk()

    return {line: shown for line, shown in tour.effects.items() if shown}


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
    deadline: float                          # when the last visit may start
    visits_left: int = MAX_VISITS
    effects: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def walk(self, known: frozenset[str] = frozenset(), levels: int = MAX_LEVELS) -> None:
        """Visit the places of this screen that are not known and those inside each, and open again what was open."""
        level = level_of(self.here, known)
        gone = self._go_through(level.closed, level, levels)
        self._open_again(level)
        if gone:                             # the tabs of the pane that was open are only back now
            self._go_through(gone, level, levels)
            self._open_again(level)

    def _go_through(self, lines: Iterable[Action], level: Level, levels: int) -> list[Action]:
        """Visit places while there is time and the same window stays in front, and return those that were not there."""
        gone = []
        for line in lines:
            if self.visits_left <= 0 or self.clock() >= self.deadline or not self._is_at_home():
                break
            if self._found(line) is None:
                gone.append(line)
                continue

            self.visits_left -= 1
            if self._visit(line) and levels > 1:
                self.walk(level.known, levels - 1)

        return gone

    def _open_again(self, level: Level) -> None:
        for line in level.opened:
            self._visit(line)

    def _visit(self, line: Action) -> bool:
        """Open a place, if the app is still in front, and keep what that brought up."""
        before, found = self.here, self._found(line)
        if found is None or found.selected or self.stopped() or safety.classify(press(found), before, found):
            return False

        self.executor.run(press(found), before, self.lang)
        _, after = settle_until_stable(self.look, signature(before), WAITS,
                                       clock=self.clock, pump=self.pump, stopped=self.stopped)
        self.here = after or before
        opened = self._found(line)
        if opened is None or not opened.selected or not self._is_at_home():
            return False

        self._keep(line, before)
        return True

    def _keep(self, line: Action, before: Snapshot) -> None:
        """Keep what a tab brought up in every pane that has it. The name of a row can be the user's: it is not kept."""
        if is_named_by_content(line) or mentions(line.label, ()):
            return

        shown = set(map(controls.describe, self.here.elements))
        known = self.effects.get(line.line(), _lasting_news(before, self.here))
        self.effects[line.line()] = tuple(control for control in known if control in shown)

    def _found(self, line: Action) -> Element | None:
        opening = controls.resolve(line, self.here) if _is_in(self.here, self.app) else None
        return self.here.get(opening.target) if opening else None

    def _is_at_home(self) -> bool:
        return not self.stopped() and _place(self.here) == _place(self.home)


def _lasting_news(before: Snapshot, after: Snapshot) -> tuple[str, ...]:
    lasting = [element for element in after.elements if element.kind not in controls.CONTENT_KINDS
               and not is_content(element.label) and not mentions(element.label, ())]

    return controls.appeared(before, replace(after, elements=lasting))


def _is_in(snapshot: Snapshot, app: str) -> bool:
    return bool(app) and (snapshot.app or {}).get("bundle_id") == app


def _place(snapshot: Snapshot) -> tuple[object, ...]:
    app, binding = snapshot.app or {}, snapshot.binding
    return app.get("bundle_id"), app.get("pid"), snapshot.dialog, binding.window if binding else None
