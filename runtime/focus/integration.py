from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .. import handback
from .. import target as command_target
from ..result import FAILED, STALE, STOPPED, Result
from .enums import FocusRefusal
from .schema import FocusDecision, FocusDependencies
from .scope import FocusScope
from .timer import ThreadingScheduler

if TYPE_CHECKING:
    from ..actions import Action
    from ..executor import Executor
    from ..target import Target

_CURRENT: ContextVar[BatchLease | None] = ContextVar("focus_batch", default=None)
_NON_PHYSICAL_VERBS = frozenset({"done", "wait", "read", "look", "answer", "draw", "note", "erase", "confirm"})
_WINDOW_CHANGED_DETAIL = "the window or tab changed since the screen was read"


@dataclass(frozen=True)
class _LeaseCall:
    executor: Executor
    lease: BatchLease
    target: Target
    line: str


@dataclass(frozen=True)
class _ActiveCheck:
    executor: Executor
    action: Action
    line: str


class BatchLease:
    def __init__(self) -> None:
        self._scope: FocusScope | None = None
        self.has_borrowed = False
        self.target: Target | None = None

    def scope_for(self, executor: Executor) -> FocusScope:
        """The one focus scope shared by every action of this batch."""
        if self._scope is None:
            self._scope = FocusScope(executor._focus_dependencies())

        return self._scope

    def mark_borrowed(self, target: Target) -> None:
        """Remember that this batch has borrowed the front for its exact target."""
        self.has_borrowed = True
        self.target = target

    def close(self) -> None:
        """End the sequence and hand the front back once, whatever ended it."""
        if self._scope is not None:
            self._scope.close()


def production_dependencies(executor: Executor) -> FocusDependencies:
    """Build the focus dependencies from the executor's real reader, pointer and guards."""
    return FocusDependencies(
        reader=executor.reader,
        pointer=executor._background_pointer,
        clock=time.monotonic,
        scheduler=ThreadingScheduler(),
        should_stop=executor.stop.is_set,
        is_input_uncertain=lambda: input_is_uncertain(executor),
    )


def input_is_uncertain(executor: Executor) -> bool:
    """Whether a live takeover guard exists and cannot be trusted now."""
    takeover = getattr(executor, "takeover", None)
    health = getattr(takeover, "is_healthy", None) if takeover is not None else None
    if health is None:
        return False

    if callable(health):
        health = health()

    return not bool(health)


@contextmanager
def lease_batch() -> Iterator[BatchLease]:
    """Keep one bounded lease for the compatible actions of a known local batch."""
    lease = BatchLease()
    token = _CURRENT.set(lease)
    try:
        yield lease
    finally:
        try:
            lease.close()
        finally:
            _CURRENT.reset(token)


def ensure_target(reader: object) -> None:
    """Pin the app in front when a live action has no command target yet."""
    if command_target.current() is None and command_target.is_enabled():
        command_target.pin(reader)


def allow_pointer(executor: Executor, line: str) -> Result | None:
    """None when the pointer may act, borrowing the front only for a pinned scoped batch."""
    if executor.stop.is_set():
        return Result(STOPPED, line)
    if not command_target.is_target_behind(executor.reader):
        return None
    if not command_target.brings_window_forward():
        return Result(FAILED, line, "this needs the window in front")

    pinned = command_target.current()
    if pinned is None:
        return Result(FAILED, line, "the window could not be brought to the front")
    if executor._front_is_the_target_app():
        return Result(FAILED, line, "this needs the window in front")

    lease = _CURRENT.get()
    if lease is not None and has_window_proof(pinned):
        return _borrow(_LeaseCall(executor, lease, pinned, line))

    return remember_and_bring_forward(executor, pinned, line)


def remember_and_bring_forward(executor: Executor, pinned: Target, line: str) -> Result | None:
    """The single-action front fallback: remember the user's place and bring the target up."""
    taken = handback.remember(executor.reader, pinned.pid, executor._background_pointer)
    if taken is None:
        return Result(FAILED, line, "the window could not be brought to the front")

    executor._ctx.handback = taken
    if executor.stop.is_set():
        executor._ctx.handback = None
        return Result(STOPPED, line)
    if not pinned.bring_forward(executor.reader):
        return Result(FAILED, line, "the window could not be brought to the front")

    executor._ctx.brought_forward = True
    return None


def has_window_proof(pinned: Target) -> bool:
    """Whether the pinned target carries an exact process and window identity."""
    return pinned.window is not None and pinned.window_number is not None


def _borrow(call: _LeaseCall) -> Result | None:
    refused = _enter_using(call, keep=True)
    if refused is not None:
        return refused

    call.lease.mark_borrowed(call.target)
    return None


def revalidate_at_start(executor: Executor, action: Action, line: str) -> Result | None:
    """Recheck the active lease before an action's checks when the target already holds the front."""
    return _validate_active(_ActiveCheck(executor, action, line), keep=False)


def lock_dispatch(executor: Executor, action: Action, line: str) -> Result | None:
    """Recheck and hold the lease lock across the action's physical dispatch."""
    return _validate_active(_ActiveCheck(executor, action, line), keep=True)


def _validate_active(check: _ActiveCheck, keep: bool) -> Result | None:
    if check.action.verb in _NON_PHYSICAL_VERBS:
        return None

    lease = _CURRENT.get()
    if lease is None or not lease.has_borrowed:
        return None
    if lease.target is None:
        return Result(FAILED, check.line, "this needs the window in front")

    pinned = command_target.current()
    if pinned is None or not same_target(lease.target, pinned) or not has_window_proof(pinned):
        return Result(FAILED, check.line, "this needs the window in front")

    return _enter_using(_LeaseCall(check.executor, lease, pinned, check.line), keep=keep)


def same_target(first: Target, second: Target) -> bool:
    """Whether both targets name the same process and exact window number."""
    return int(first.pid) == int(second.pid) and first.window_number == second.window_number


def _enter_using(call: _LeaseCall, keep: bool) -> Result | None:
    scope = call.lease.scope_for(call.executor)
    context = scope.using(call.target)
    decision = context.__enter__()
    if not decision.is_allowed:
        context.__exit__(None, None, None)
        return refusal_result(decision.refusal, call.line)

    _record_activation(call.executor, decision)
    stack = getattr(call.executor._ctx, "focus_stack", None)
    if not keep or stack is None:
        context.__exit__(None, None, None)
        return None

    stack.push(context)
    return None


def _record_activation(executor: Executor, decision: FocusDecision) -> None:
    if not decision.is_reused:
        executor._ctx.brought_forward = True


def refusal_result(refusal: FocusRefusal | None, line: str) -> Result:
    """Map a focus refusal to the existing stop, stale or front refusal result."""
    if refusal in (FocusRefusal.STOPPED, FocusRefusal.INPUT_UNCERTAIN, FocusRefusal.USER_TAKEOVER):
        return Result(STOPPED, line)
    if refusal is FocusRefusal.TARGET_CLOSED:
        return Result(FAILED, line, command_target.WINDOW_CLOSED)
    if refusal in (FocusRefusal.MODAL_CHANGE, FocusRefusal.WINDOW_CHANGED):
        return Result(STALE, line, _WINDOW_CHANGED_DETAIL)

    return Result(FAILED, line, "this needs the window in front")
