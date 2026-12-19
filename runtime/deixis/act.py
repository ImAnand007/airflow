from __future__ import annotations

import time
from typing import Protocol

from ..actions import Action, parse_line
from ..snapshot import Snapshot
from ..executor import REFUSED, STOPPED, Result
from .schema import Pointed

MILLISECONDS_PER_SECOND = 1000.0
DETAIL = "pointed at while it was said"


class Executing(Protocol):
    def run(self, action: Action, snap: Snapshot | None, lang_code: str, wait: bool = True) -> Result:
        """Carry out one action line, through the confirmation gate."""


class Reporting(Protocol):
    lang: str
    t0: float
    actions: list
    finished: bool
    refused: bool
    stopped: bool


def _entry(result: Result, started_at: float) -> dict:
    """One action as a session report keeps it, its time in milliseconds from `started_at`."""
    elapsed = (time.perf_counter() - started_at) * MILLISECONDS_PER_SECOND - result.ms
    return {"line": result.action, "status": result.status, "detail": DETAIL, "fallback": result.fallback,
            "risk": result.risk, "ms": result.ms, "label": result.label, "app": result.app, "t": round(elapsed, 1)}


def carry_out(pointed: Pointed, executor: Executing, report: Reporting) -> None:
    """Run the lines in order, each through the executor and its confirmation gate, on the screen
    they were resolved on. The first one that does not happen ends it; all of them happening
    finishes the report."""
    for line in pointed.lines:
        result = executor.run(parse_line(line), pointed.snapshot, report.lang)
        report.actions.append(_entry(result, report.t0))
        report.refused = report.refused or result.status == REFUSED
        report.stopped = report.stopped or result.status == STOPPED
        if not result.ok:
            return

    report.finished = True
