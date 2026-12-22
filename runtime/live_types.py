from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass, field
from typing import NamedTuple

from .revision import Ticket


class _ActionResult(NamedTuple):
    """One action's outcome, written by the worker and read by finish()."""
    line: str
    status: str
    detail: str
    risk: str | None
    t0: float
    t1: float


@dataclass
class LiveReport:
    lang: str = ""
    transcript: str = ""
    actions: list = field(default_factory=list)      # [{"line", "status", "detail", "source", "t"}], t in ms from the end of speech
    ms_first_action: float | None = None             # negative: it started before the speaker finished
    ms_done: float | None = None                     # end of speech -> last action finished
    fast_actions: int = 0
    misfires: list = field(default_factory=list)
    brain_calls: list = field(default_factory=list)
    used_brain: bool = False
    local_drafted: bool = False        # its first action was decided while the user spoke
    cloud_calls: int = 0
    cost_usd: float = 0.0
    error: str = ""
    answer: str = ""                                  # what the agent tells the user (the result of a question or a task)
    finished: bool = False
    is_finished_by_planner: bool = False              # the last clause's own verdict: it finished, whatever failed on the way
    refused: bool = False                             # the user answered no: the request ended there


@dataclass
class _Job:
    """One action submitted to the worker, with the future its command waits on."""
    line: str
    lang: str
    results: list[_ActionResult]
    future: Future
    ticket: Ticket | None = None      # the words it answers: dropped once they are no longer the request
    repeat: bool = False              # run again and again until told to stop


@dataclass
class _Run:
    """What the last request that finished did, so "again" can do it once more.

    lines: the action lines it carried out, in the order they ran. at: when it finished, on the
    same clock as the age test. has_ids: a line names an element (#N), whose id means something
    else on another screen. clean: the whole request ran, everything came out done, nothing was
    put to the user to confirm and nothing carried a risk. bundle_id: the app the actions were
    sent to, read before the first of them ran, so "again" only repeats on the screen the request
    was about.
    """
    lines: tuple[str, ...]
    at: float
    has_ids: bool
    clean: bool
    bundle_id: str = ""
