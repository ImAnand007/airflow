from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from itertools import chain
from typing import TYPE_CHECKING

from .. import preferences
from ..guide.gate import GUIDE_MODE
from . import store
from .course import Course, in_background
from .perform import Performer

if TYPE_CHECKING:
    from ..actions import Action
    from ..executor import Executor
    from ..result import Result
    from ..session_types import Report
    from ..snapshot import Snapshot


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
    courses: list[Course] | None = None      # those of the user's command, kept by whoever can be told it was wrong
    monotonic: Callable[[], float]
    learn_later: Callable[[Callable[[], None]], None] = staticmethod(in_background)

    def _open_course(self, opening: Opening) -> None:
        """Load what is known and carry out a request that is known already."""
        if self._is_guiding() or not store.is_enabled():
            return

        performer = Performer(self.ex, lambda: self._read_front(None), self.reader.pump, self.monotonic, opening.is_over,
                              opening.may_run)
        try:
            world = store.load()
        except (OSError, ValueError):        # a file that is not safe to read is no reason to fail the command
            return
        self.course = Course(opening.report, opening.history, performer, self.brain, _elapsed(opening.started),
                             self.learn_later, world)
        if self.course.is_whole:
            self.course.begin(self._front_bundle())

    def _saw(self, snapshot: Snapshot) -> None:
        if self.course is not None:
            self.course.saw(snapshot)

    def _learned_notes(self, snapshot: Snapshot) -> list[str]:
        """Take this turn's read as the effect of the last step, and give the planner what is known here."""
        self._saw(snapshot)
        if self.course is None:
            return []

        return self.course.notes(str((snapshot.app or {}).get("bundle_id") or ""))

    def _follow_learned(self, action: Action, plan: Iterator[Action]) -> Action | None:
        """Perform a line that finds its own control and what follows it, up to a line that is the session's to run."""
        return self.course.follow(chain((action,), plan)) if self.course is not None else None

    def _keep_step(self, action: Action, snapshot: Snapshot, result: Result) -> None:
        if self.course is not None:
            self.course.record(action, snapshot, result)

    def _close_course(self) -> None:
        """Read the effect of a last step nobody has looked at yet, then learn from the task."""
        course, self.course = self.course, None
        if course is None:
            return
        if course.trace.before is not None and course.report.finished:
            in_menus = course.trace.steps[-1] is not None and course.trace.steps[-1].action.kind == "menu"
            course.saw(self._read_front(None) if in_menus else self._window_only())
        course.finish()
        if self.courses is not None:
            self.courses.append(course)

    def _is_guiding(self) -> bool:
        return getattr(self.ex, "active", False) or preferences.mode() == GUIDE_MODE

    def _front_bundle(self) -> str:
        return str((self.reader.front() or {}).get("bundle_id") or "")


def _elapsed(started: float) -> Callable[[], float]:
    return lambda: round((time.perf_counter() - started) * 1e3, 1)
