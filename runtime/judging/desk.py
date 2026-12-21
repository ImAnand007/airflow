from __future__ import annotations

from collections.abc import Callable
from threading import Lock
from typing import TYPE_CHECKING

from ..judge.settings import JudgeSettings, current
from .completion import Completion, should_replan
from .core import Counters, Judging, build
from .staleness import Change, asks_for_a_new_plan

if TYPE_CHECKING:
    from ..session_types import Report

SettingsReader = Callable[[], JudgeSettings]


class Desk:
    def __init__(self, planner: object, judging: Judging | None = None, *,
                 settings: SettingsReader | None = None) -> None:
        """Hold the planner: the judge is built from the current settings when first asked."""
        self._planner = planner
        self._read_settings = settings if settings is not None else current
        self._counters = judging.counters if judging is not None else Counters()
        self._judging = judging
        self._built_from = self._read_settings() if judging is not None else None
        self._on_checking: Callable[[bool], None] | None = None
        self._lock = Lock()

    @property
    def on_checking(self) -> Callable[[bool], None] | None:
        """The listener told while a judge request is in flight."""
        return self._on_checking

    @on_checking.setter
    def on_checking(self, callback: Callable[[bool], None] | None) -> None:
        """Keep the listener and give it to the judge in use and to every judge built later."""
        with self._lock:
            self._on_checking = callback
            if self._judging is not None:
                self._judging.on_checking = callback

    def judge(self) -> Judging | None:
        """The judge for the current settings, rebuilt when the person turns it on, off or changes model."""
        settings = self._read_settings()
        with self._lock:
            if settings != self._built_from:
                self._replace(settings)

            return self._judging

    def complete(self, completion: Completion) -> bool:
        """Whether a declared done needs another planner turn."""
        return should_replan(completion, self.judge())

    def replan(self, change: Change, is_private: bool) -> bool | None:
        """Whether an unexpected change needs a new plan; None when no judge can answer."""
        return asks_for_a_new_plan(change, self.judge(), is_private)

    def record(self, report: Report) -> None:
        """Keep what the judge cost in the session report, without building an unused one."""
        report.judge_calls = self._counters.calls
        report.judge_ms = round(self._counters.milliseconds, 1)
        report.judge_fallbacks = self._counters.fallbacks
        report.judge_objections = self._counters.objections
        report.judge_overruled = self._counters.overrules

    def _replace(self, settings: JudgeSettings) -> None:
        """Build the judge for the new settings and let it report into the session's counters."""
        judging = build(self._planner, settings)
        if judging is not None:
            judging.use_counters(self._counters)
            judging.on_checking = self._on_checking

        self._judging = judging
        self._built_from = settings
