from __future__ import annotations

import inspect
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from . import draftprivacy, historyprivacy
from .actions import Action
from .recall.access import trusted
from .result import DONE
from .snapshot import Snapshot

MAX_EXCHANGES = 4
MAX_AGE_IN_SECONDS = 180.0
MAX_REQUEST_CHARS = 160
UNKNOWN_INTENT = "none"
FINISHED, REFUSED, FAILED, NOTHING = "finished", "refused", "failed", "nothing done"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPT_FILE = os.path.join(ROOT, "data", "prompts", "recent.txt")
_HEADER: str | None = None


def header() -> str:
    """The fixed line that tells the planner what these exchanges are and what they are not."""
    global _HEADER
    if _HEADER is None:
        with open(PROMPT_FILE, encoding="utf-8") as file:
            _HEADER = " ".join(file.read().split())
    return _HEADER


@dataclass(frozen=True)
class Place:
    bundle_id: str
    window: object
    url: str


def place_of(snapshot: Snapshot | None) -> Place | None:
    """The app, window and document a follow-up belongs to, or None when private or unreadable."""
    if snapshot is None or not isinstance(snapshot.app, dict) or draftprivacy.is_private_snapshot(snapshot):
        return None
    binding = getattr(snapshot, "binding", None)
    bundle_id = str(snapshot.app.get("bundle_id") or "")
    window = getattr(binding, "window", None)
    if not bundle_id or window is None:
        return None
    return Place(bundle_id, window, str(getattr(binding, "url", "") or ""))


@dataclass(frozen=True)
class Exchange:
    request: str
    lines: tuple[str, ...]
    ended: str
    is_task: bool

    @classmethod
    def of(cls, request: str, report: object, is_task: bool) -> "Exchange":
        """Read one exchange off the report of the command that ran it."""
        lines = tuple(a["line"] for a in report.actions if a.get("status") == DONE)
        return cls(_request_line(request), lines, _ended(report), is_task)


@dataclass(frozen=True)
class Use:
    active: bool
    is_task: bool
    should_attach: bool = False


INACTIVE = Use(False, False)
_Kept = tuple[float, Exchange]


class Recent:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        """Keep the recent exchange of one place in memory, and nothing on disk."""
        self._clock = clock
        self._place: Place | None = None
        self._kept: list[_Kept] = []

    def clear(self) -> None:
        """Forget every exchange kept for the current place."""
        self._place = None
        self._kept = []

    def record(self, snapshot: Snapshot | None, exchange: Exchange) -> None:
        """Keep one exchange for its place, dropping what is too old or beyond the limit."""
        place = place_of(snapshot)
        if place is None:
            self.clear()
            return
        self._refresh(place)
        self._place = place
        self._kept.append((self._clock(), exchange))
        del self._kept[:-MAX_EXCHANGES]

    def use(self, intent: str, snapshot: Snapshot | None, *, planner: object | None) -> Use:
        """Whether a follow-up may be planned with the exchanges kept here."""
        if not trusted() or planner is None or not self._kept:
            return INACTIVE
        self._refresh(place_of(snapshot))
        if not self._kept:
            return INACTIVE
        return Use(intent == UNKNOWN_INTENT, self._kept[-1][1].is_task, True)

    @contextmanager
    def attached(self, session: object, use: Use) -> Iterator[object]:
        """A planner that is told the kept exchanges as a note while the follow-up is planned."""
        brain = getattr(session, "brain", None)
        if not trusted() or not use.should_attach or not callable(getattr(brain, "plan", None)):
            yield session
            return
        note = self._note_text(not getattr(brain, "sees_content", True))
        if not note:
            yield session
            return
        session.brain = _NoteBrain(brain, note)
        try:
            yield session
        finally:
            session.brain = brain

    def _refresh(self, place: Place | None) -> None:
        if place is None or place != self._place:
            self.clear()
            return
        cutoff = self._clock() - MAX_AGE_IN_SECONDS
        self._kept = [kept for kept in self._kept if kept[0] >= cutoff]

    def _note_text(self, controls: bool) -> str:
        lines = [header()]
        lines += [_exchange_line(number, kept[1], controls) for number, kept in enumerate(self._kept, start=1)]
        return "\n".join(lines)


class _NoteBrain:
    def __init__(self, brain: object, note: str) -> None:
        self._brain = brain
        self._note = note
        self.plan = _forwarding_plan(brain, note)

    def __getattr__(self, name: str) -> object:
        return getattr(self._brain, name)

    def __setattr__(self, name: str, value: object) -> None:
        if name in ("_brain", "_note", "plan"):
            object.__setattr__(self, name, value)
            return
        setattr(self._brain, name, value)


def _forwarding_plan(brain: object, note: str) -> Callable[..., Iterator[Action]]:
    """The brain's own plan signature, with this note added to the notes it is given."""
    signature = inspect.signature(brain.plan)

    def plan(*args: object, **kwargs: object) -> Iterator[Action]:
        bound = signature.bind(*args, **kwargs)
        if "notes" in signature.parameters:
            bound.arguments["notes"] = [*(bound.arguments.get("notes") or []), note]
        yield from brain.plan(*bound.args, **bound.kwargs)

    plan.__signature__ = signature
    return plan


def _ended(report: object) -> str:
    if getattr(report, "refused", False):
        return REFUSED
    if getattr(report, "error", ""):
        return FAILED
    if any(a.get("status") == DONE for a in getattr(report, "actions", ())):
        return FINISHED
    return NOTHING


def _exchange_line(number: int, exchange: Exchange, controls: bool) -> str:
    shown = historyprivacy.planner_history(exchange.lines, controls=controls)
    done = ", ".join(shown) if shown else "(nothing)"
    return f"{number}. asked: {exchange.request} | did: {done} | ended: {exchange.ended}"


def _request_line(request: str) -> str:
    return " ".join(str(request or "").split())[:MAX_REQUEST_CHARS]
