from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from . import store
from .phrasing import captured
from .record import Trace
from .schema import Request, World

if TYPE_CHECKING:
    from ..session_types import Report


def forget(report: Report, trace: Trace) -> None:
    """Take back what a task taught, now or once its learning is due, and mark the older skills it used as failed."""
    trace.is_wrong = True                    # set before the lock is asked for: a learning that waits for it stays out
    store.update(lambda world: _without(world, report, trace))


def _without(world: World, report: Report, trace: Trace) -> World:
    ran = {line.text or "" for line in trace.ran}
    older = {name: skill for name, skill in world.skills.items() if name in ran} | trace.older
    skills = {name: older[name].scored(False) if name in older else skill
              for name, skill in world.skills.items() if name not in trace.taught}
    used = trace.taught | older.keys()

    return replace(world, skills=skills, requests=tuple(
        request for request in world.requests if not _carries_out(request, report, used)))


def _carries_out(request: Request, report: Report, used: set[str]) -> bool:
    """Whether a request answers the sentence of this task with a skill the task used."""
    is_the_sentence = request.lang == report.lang and captured(request.ask, report.transcript, report.lang) is not None

    return is_the_sentence and any(line.text in used for line in request.lines)
