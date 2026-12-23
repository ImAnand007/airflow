from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from itertools import chain
from typing import TYPE_CHECKING

from .. import menus, preferences
from ..guide.gate import GUIDE_MODE
from ..result import FAILED
from ..scrollarea import areas_around
from . import layers, store
from .controls import is_shown
from .course import Course, in_background
from .perform import Performer
from .schema import World

if TYPE_CHECKING:
    from ..actions import Action
    from ..executor import Executor
    from ..result import Result
    from ..session_types import Report
    from ..snapshot import Snapshot

NOT_HERE = "a line that finds its own control cannot run in this task; use the ids of the screen"


@dataclass(frozen=True)
class Opening:
    report: Report
    history: list[str]
    started: float
    is_over: Callable[[], bool]              # a stop was asked for, or the words are no longer the request
    may_run: Callable[[Action], bool]        # whether this sentence may do what a line does


class LearnedSession:
    brain: object
    ex: Executor
    reader: object
    course: Course | None = None
    planned_on: Snapshot | None = None       # the screen the lines of this turn answer
    courses: list[Course] | None = None      # those of the user's command, kept by whoever can be told it was wrong
    monotonic: Callable[[], float]
    learn_later: Callable[[Callable[[], None]], None] = staticmethod(in_background)

    def _open_course(self, opening: Opening) -> None:
        """Load what is known and carry out a request that is known already. With learning off, only follow the task."""
        if self._is_guiding():
            return

        performer = Performer(self.ex, lambda: self._read_front(None), lambda seconds: self.reader.pump(seconds),
                              self.monotonic, opening.is_over, opening.may_run,
                              lambda line: self.planned_on is None or is_shown(line, self.planned_on),
                              lambda handles: areas_around(self.reader.ax, handles),
                              lambda item: menus.announces_a_menu(self.reader.ax, item.handle))
        try:
            world = layers.load() if store.is_enabled() else World()
        except (OSError, ValueError):        # a file that is not safe to read is no reason to fail the command
            return
        self.course = Course(opening.report, opening.history, performer, self.brain, _elapsed(opening.started),
                             self.learn_later, world)
        if self.course.is_whole and world != World():
            self.course.begin(self._front_bundle())

    def _saw(self, snapshot: Snapshot) -> None:
        if self.course is not None:
            self.course.saw(snapshot)

    def _learned_notes(self, snapshot: Snapshot) -> list[str]:
        """Take this turn's read as the effect of the last step, and give the planner what is known here."""
        self.planned_on = snapshot
        self._saw(snapshot)
        if self.course is None:
            return []

        return self.course.notes(str((snapshot.app or {}).get("bundle_id") or ""))

    def _follow_learned(self, action: Action, plan: Iterator[Action], history: list[str],
                        snapshot: Snapshot) -> Action | None:
        """Perform a line that finds its own control and what follows it, up to a line that is the session's to run.

        The snapshot is the read after the last step, whose effect would be taken for that of these lines.
        """
        self._saw(snapshot)
        if self.course is None:
            history.append(f"{action.line()}   -> {FAILED}: {NOT_HERE}")
            return None

        return self.course.follow(chain((action,), plan))

    def _screen_for(self, left: Action, snapshot: Snapshot) -> Snapshot:
        """The screen a line that was left to the session is checked on: a new read when it names a control by number."""
        if left.verb == "done":
            return self._window_only()

        return self._read_front(None) if left.target is not None else snapshot

    def _keep_step(self, action: Action, snapshot: Snapshot, result: Result) -> None:
        if self.course is not None:
            self.course.record(action, snapshot, result)

    def _close_course(self) -> None:
        """Read the effect of a last step nobody has looked at yet, then learn from the task."""
        course, self.course = self.course, None
        if course is None or not store.is_enabled():
            return
        if course.trace.before is not None and course.report.finished:
            in_menus = course.trace.steps[-1] is not None and course.trace.steps[-1].action.kind == "menu"
            course.saw(self._read_front(None) if in_menus else self._window_only())
        course.finish()
        if self.courses is not None:
            self.courses.append(course)

    def _teach_nothing(self) -> None:
        """Learn nothing from a task that waited for something: its steps alone would run before it happens."""
        if self.course is not None:
            self.course.leave()

    def _is_guiding(self) -> bool:
        return getattr(self.ex, "active", False) or preferences.mode() == GUIDE_MODE

    def _front_bundle(self) -> str:
        return str((self.reader.front() or {}).get("bundle_id") or "")


def _elapsed(started: float) -> Callable[[], float]:
    return lambda: round((time.perf_counter() - started) * 1e3, 1)
