from __future__ import annotations

from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Protocol

from .. import handback
from .. import target as command_target
from ..handback import Handback
from ..result import FAILED, STALE, STOPPED, Result
from ..safety import StopFlag
from .enums import FocusRefusal
from .limits import IDLE_BORROW_LIMIT_IN_SECONDS, TOTAL_BORROW_LIMIT_IN_SECONDS
from .schema import FocusDecision, FocusDependencies
from .scope import FocusScope

if TYPE_CHECKING:
    from ..actions import Action
    from ..target import Target

_CURRENT: ContextVar[BatchLease | None] = ContextVar("focus_batch", default=None)
_FRAME: ContextVar[list[tuple[AbstractContextManager[FocusDecision], BatchLease]] | None] = ContextVar(
    "focus_dispatch", default=None)
_NON_PHYSICAL_VERBS = frozenset({"done", "wait", "read", "look", "answer", "draw", "note", "erase", "confirm"})
_WINDOW_CHANGED_DETAIL = "the window or tab changed since the screen was read"


class FocusActionHost(Protocol):
    reader: object
    stop: StopFlag
    def focus_dependencies(self) -> FocusDependencies: ...
    def focus_acting(self) -> AbstractContextManager[object]: ...
    def focus_set_handback(self, taken: Handback | None) -> None: ...
    def focus_mark_brought_forward(self) -> None: ...


class BatchLease:
    def __init__(self, is_eligible: bool = True) -> None:
        self.is_eligible = is_eligible
        self._scope: FocusScope | None = None
        self._host: FocusActionHost | None = None
        self._dependencies: FocusDependencies | None = None
        self._deadline_in_seconds: float | None = None
        self._last_activity_in_seconds: float | None = None
        self._takeover: AbstractContextManager[object] | None = None
        self.owns_pin = False
        self.has_borrowed = False
        self.target: Target | None = None

    def _ensure(self, host: FocusActionHost) -> tuple[FocusScope, FocusDependencies]:
        scope, dependencies = self._scope, self._dependencies
        if scope is None or dependencies is None:
            dependencies = host.focus_dependencies()
            scope = FocusScope(dependencies)
            self._scope, self._dependencies, self._host = scope, dependencies, host
        return scope, dependencies

    def mark_borrowed(self, target: Target, started_at: float) -> None:
        """Remember that this batch borrowed the front for its exact target."""
        self.has_borrowed = True
        self.target = target
        self._deadline_in_seconds = started_at + TOTAL_BORROW_LIMIT_IN_SECONDS
        self._last_activity_in_seconds = self._dependencies.clock() if self._dependencies else started_at
        if self._takeover is None and self._host is not None:
            self._takeover = self._host.focus_acting()
            self._takeover.__enter__()

    def mark_activity(self) -> None:
        if self._dependencies is not None:
            self._last_activity_in_seconds = self._dependencies.clock()

    def can_reuse(self) -> bool:
        """Whether the one borrow is still active and inside both time limits."""
        if not self.has_borrowed:
            return True
        if self._scope is None or not self._scope.is_active or self._dependencies is None:
            return False

        now = self._dependencies.clock()
        if self._deadline_in_seconds is not None and now >= self._deadline_in_seconds:
            return False
        if self._last_activity_in_seconds is None:
            return True
        return now < self._last_activity_in_seconds + IDLE_BORROW_LIMIT_IN_SECONDS

    def reached_deadline(self) -> bool:
        """Whether the action must stop because the borrow is gone or past its hard limit."""
        if not self.has_borrowed or self._dependencies is None:
            return False
        if self._scope is not None and not self._scope.is_active:
            return True
        return self._deadline_in_seconds is not None and self._dependencies.clock() >= self._deadline_in_seconds

    def is_stopped(self) -> bool:
        """Whether a stop or uncertain input guard already refuses this borrow."""
        if self._dependencies is None:
            return False
        return self._dependencies.should_stop() or self._dependencies.is_input_uncertain()

    def close_scope(self) -> None:
        if self._scope is not None:
            self._scope.close()

    def close(self) -> None:
        """End the sequence and hand the front back once, whatever ended it."""
        try:
            self.close_scope()
        finally:
            try:
                if self._takeover is not None:
                    self._takeover.__exit__(None, None, None)
                    self._takeover = None
            finally:
                if self.owns_pin:
                    self.owns_pin = False
                    command_target.clear()


def input_is_uncertain(source: object) -> bool:
    """Whether a live takeover guard exists and cannot be trusted now."""
    takeover = getattr(source, "takeover", None)
    health = getattr(takeover, "is_healthy", None) if takeover is not None else None
    if health is None:
        return False

    return not bool(health() if callable(health) else health)


@contextmanager
def lease_batch(is_eligible: bool = True) -> Iterator[BatchLease]:
    """Keep one bounded lease for the compatible actions of a known local batch."""
    lease = BatchLease(is_eligible)
    token = _CURRENT.set(lease)
    try:
        yield lease
    finally:
        try:
            lease.close()
        finally:
            _CURRENT.reset(token)


def ensure_target(reader: object) -> None:
    """Pin the app in front during a batch when no command target is pinned yet."""
    lease = _CURRENT.get()
    if lease is None or command_target.current() is not None or not command_target.is_enabled():
        return

    if command_target.pin(reader) is not None:
        lease.owns_pin = True


def allow_pointer(host: FocusActionHost, line: str) -> Result | None:
    """None when the pointer may act, borrowing the front only for a pinned scoped batch."""
    if host.stop.is_set():
        return Result(STOPPED, line)
    if not command_target.is_target_behind(host.reader):
        return None
    if not command_target.brings_window_forward():
        return Result(FAILED, line, "this needs the window in front")

    pinned = command_target.current()
    if pinned is None:
        return Result(FAILED, line, "the window could not be brought to the front")
    if pinned.in_front(host.reader):
        return Result(FAILED, line, "this needs the window in front")

    lease = _CURRENT.get()
    if lease is not None and lease.is_eligible and has_window_proof(pinned):
        if lease.has_borrowed:
            return _reuse_active(host, lease, pinned, line, keep=False)

        started_at = lease._ensure(host)[1].clock()
        refused = _enter_using(host, lease, pinned, line, keep=True)
        if refused is not None:
            return refused
        lease.mark_borrowed(pinned, started_at)
        return None
    if lease is not None and lease.has_borrowed:
        return Result(FAILED, line, "this needs the window in front")

    return remember_and_bring_forward(host, pinned, line)


def remember_and_bring_forward(host: FocusActionHost, pinned: Target, line: str) -> Result | None:
    """The single-action front fallback: remember the user's place and bring the target up."""
    pointer = host.focus_dependencies().pointer
    taken = handback.remember(host.reader, pinned.pid, pointer)
    if taken is None:
        return Result(FAILED, line, "the window could not be brought to the front")

    host.focus_set_handback(taken)
    if host.stop.is_set():
        host.focus_set_handback(None)
        return Result(STOPPED, line)
    if not pinned.bring_forward(host.reader):
        return Result(FAILED, line, "the window could not be brought to the front")

    host.focus_mark_brought_forward()
    return None


def has_window_proof(pinned: Target) -> bool:
    """Whether the pinned target carries an exact process and window identity."""
    return pinned.window is not None and pinned.window_number is not None


def revalidate_at_start(host: FocusActionHost, action: Action, line: str) -> Result | None:
    """Recheck the active lease before an action's checks when the target already holds the front."""
    return _validate_active(host, action, line, keep=False)


@contextmanager
def dispatch(host: FocusActionHost, action: Action, line: str) -> Iterator[Result | None]:
    """Recheck the active lease and hold it across the action's physical dispatch."""
    held: list[tuple[AbstractContextManager[FocusDecision], BatchLease]] = []
    token = _FRAME.set(held)
    try:
        yield _validate_active(host, action, line, keep=True)
    finally:
        while held:
            context, lease = held.pop()
            try:
                context.__exit__(None, None, None)
            finally:
                lease.mark_activity()
        _FRAME.reset(token)


def _validate_active(host: FocusActionHost, action: Action, line: str, keep: bool) -> Result | None:
    lease = _CURRENT.get()
    if action.verb in _NON_PHYSICAL_VERBS or lease is None or not lease.has_borrowed:
        return None
    if lease.target is None:
        return Result(FAILED, line, "this needs the window in front")

    pinned = command_target.current()
    if pinned is None or not same_target(lease.target, pinned) or not has_window_proof(pinned):
        return Result(FAILED, line, "this needs the window in front")

    return _reuse_active(host, lease, pinned, line, keep)


def _reuse_active(host: FocusActionHost, lease: BatchLease, pinned: Target, line: str, keep: bool) -> Result | None:
    if lease.is_stopped():
        lease.close_scope()
        return Result(STOPPED, line)
    if not lease.can_reuse():
        lease.close_scope()
        return Result(FAILED, line, "this needs the window in front")
    return _enter_using(host, lease, pinned, line, keep)


def same_target(first: Target, second: Target) -> bool:
    """Whether both targets name the same process and exact window number."""
    return int(first.pid) == int(second.pid) and first.window_number == second.window_number


def _enter_using(host: FocusActionHost, lease: BatchLease, target: Target, line: str, keep: bool) -> Result | None:
    scope, _ = lease._ensure(host)
    context = scope.using(target)
    decision = context.__enter__()
    if not decision.is_allowed:
        context.__exit__(None, None, None)
        return refusal_result(decision.refusal, line)
    if lease.has_borrowed and not decision.is_reused:
        context.__exit__(None, None, None)
        lease.close_scope()
        return Result(FAILED, line, "this needs the window in front")

    if not decision.is_reused:
        host.focus_mark_brought_forward()
    held = _FRAME.get()
    if keep and held is not None:
        held.append((context, lease))
    else:
        context.__exit__(None, None, None)
        lease.mark_activity()
    return None


def action_stopped() -> bool:
    """Whether the current action must stop because its focus lease reached its deadline."""
    lease = _CURRENT.get()
    return lease is not None and lease.reached_deadline()


def refusal_result(refusal: FocusRefusal | None, line: str) -> Result:
    """Map a focus refusal to the existing stop, stale or front refusal result."""
    if refusal in (FocusRefusal.STOPPED, FocusRefusal.INPUT_UNCERTAIN, FocusRefusal.USER_TAKEOVER):
        return Result(STOPPED, line)
    if refusal is FocusRefusal.TARGET_CLOSED:
        return Result(FAILED, line, command_target.WINDOW_CLOSED)
    if refusal in (FocusRefusal.MODAL_CHANGE, FocusRefusal.WINDOW_CHANGED):
        return Result(STALE, line, _WINDOW_CHANGED_DETAIL)

    return Result(FAILED, line, "this needs the window in front")
