from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace

from .. import handback
from ..handback import Handback
from ..target import Target
from .enums import FocusRefusal
from .schema import ActiveBorrow, FocusDecision, FocusDependencies, FocusPolicy
from .window import is_in_front, window_refusal


class FocusScope:
    def __init__(self, dependencies: FocusDependencies, policy: FocusPolicy = FocusPolicy()) -> None:
        """Borrow the front for adjacent operations on one exact window, then give it back safely."""
        self._dependencies = dependencies
        self._policy = policy
        self._lock = threading.RLock()
        self._active: ActiveBorrow | None = None
        self._total_deadline_in_seconds: float | None = None
        self._closed = False
        self._expired = False
        self._timer_handle: object | None = None
        self._timer_generation = 0

    def __enter__(self) -> FocusScope:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    @contextmanager
    def using(self, target: Target) -> Iterator[FocusDecision]:
        """Validate or borrow the front for one action, holding the dispatch lock across the body."""
        with self._lock:
            decision = self._allow_locked(target, self._dependencies.clock())
            if not decision.is_allowed:
                yield decision
                return
            try:
                yield decision
            finally:
                self._finish_activity_locked()

    def close(self) -> None:
        """Give the front back once and end this sequence."""
        with self._lock:
            self._closed = True
            self._total_deadline_in_seconds = None
            self._release_active_locked(allow_handback=True, should_close=True)

    def _allow_locked(self, target: Target, now: float) -> FocusDecision:
        if self._expired:
            return self._refused(FocusRefusal.EXPIRED)

        safety = self._safety_refusal_locked()
        if safety is not None:
            return self._refused(safety)

        if self._total_deadline_in_seconds is not None and now >= self._total_deadline_in_seconds:
            self._expire_total_locked()
            return self._refused(FocusRefusal.EXPIRED)

        if self._closed:
            return self._refused(FocusRefusal.CLOSED)

        if self._active is not None:
            refusal = self._validate_active_locked(self._active)
            if refusal is not None:
                return self._refused(refusal)
            if self._same_target(self._active.target, target):
                self._active = replace(self._active, last_activity_in_seconds=now)
                self._schedule_timer_locked(now)
                return FocusDecision(is_allowed=True, is_reused=True)
            self._release_active_locked(allow_handback=True, should_close=False)

        return self._acquire_locked(target, now)

    def _acquire_locked(self, target: Target, now: float) -> FocusDecision:
        refusal = window_refusal(self._dependencies.reader, target)
        if refusal is not None:
            return self._refused(refusal)

        taken = handback.remember(self._dependencies.reader, int(target.pid), self._dependencies.pointer,
                                  clock=self._dependencies.clock)
        if taken is None:
            return self._refused(FocusRefusal.NO_HANDBACK)

        safety = self._safety_refusal_locked()
        if safety is not None:
            return self._refused(safety)

        if not target.bring_forward(self._dependencies.reader):
            return self._activation_failed_locked(taken)

        safety = self._safety_refusal_locked()
        if safety is not None:
            return self._refused(safety)

        return self._confirm_borrow_locked(target, taken)

    def _activation_failed_locked(self, taken: Handback) -> FocusDecision:
        if is_in_front(self._dependencies.reader, int(taken.target_pid)):
            self._give_back_locked(taken)
        return self._refused(FocusRefusal.ACTIVATION_FAILED)

    def _confirm_borrow_locked(self, target: Target, taken: Handback) -> FocusDecision:
        if not is_in_front(self._dependencies.reader, int(target.pid)):
            return self._refused(FocusRefusal.ACTIVATION_FAILED)

        refusal = window_refusal(self._dependencies.reader, target)
        if refusal is not None:
            self._give_back_locked(taken)
            return self._refused(refusal)

        now = self._dependencies.clock()
        if self._total_deadline_in_seconds is None:
            self._total_deadline_in_seconds = now + self._policy.total_limit_in_seconds
        if now >= self._total_deadline_in_seconds:
            self._give_back_locked(taken)
            self._expire_total_locked()
            return self._refused(FocusRefusal.EXPIRED)

        self._active = ActiveBorrow(target=target, handback=taken, last_activity_in_seconds=now)
        self._schedule_timer_locked(now)
        return FocusDecision(is_allowed=True)

    def _validate_active_locked(self, active: ActiveBorrow) -> FocusRefusal | None:
        if handback.hand_moved_since(active.handback, self._dependencies.pointer, clock=self._dependencies.clock):
            self._abandon_locked()
            return FocusRefusal.USER_TAKEOVER

        if not is_in_front(self._dependencies.reader, int(active.target.pid)):
            if is_in_front(self._dependencies.reader, int(active.handback.user_pid)):
                self._release_active_locked(allow_handback=True, should_close=True)
                return FocusRefusal.FOCUS_LOST
            self._abandon_locked()
            return FocusRefusal.THIRD_APP

        refusal = window_refusal(self._dependencies.reader, active.target)
        if refusal is not None:
            self._release_active_locked(allow_handback=True, should_close=True)
            return refusal
        return None

    def _finish_activity_locked(self) -> None:
        active = self._active
        if active is None:
            return

        safety = self._safety_refusal_locked()
        if safety is not None:
            return

        now = self._dependencies.clock()
        if self._validate_active_locked(active) is not None:
            return

        if self._total_deadline_in_seconds is not None and now >= self._total_deadline_in_seconds:
            self._expire_total_locked()
            return

        self._active = replace(active, last_activity_in_seconds=now)
        self._schedule_timer_locked(now)

    def _safety_refusal_locked(self) -> FocusRefusal | None:
        if self._dependencies.should_stop():
            self._abandon_locked()
            return FocusRefusal.STOPPED
        if self._dependencies.is_input_uncertain():
            self._abandon_locked()
            return FocusRefusal.INPUT_UNCERTAIN
        return None

    def _schedule_timer_locked(self, now: float) -> None:
        self._cancel_timer_locked()
        if self._active is None:
            return

        due = self._active.last_activity_in_seconds + self._policy.idle_limit_in_seconds
        if self._total_deadline_in_seconds is not None:
            due = min(due, self._total_deadline_in_seconds)

        generation = self._timer_generation
        self._timer_handle = self._dependencies.scheduler.schedule(
            max(0.0, due - now), lambda: self._on_timer(generation))

    def _cancel_timer_locked(self) -> None:
        self._timer_generation += 1
        if self._timer_handle is not None:
            self._dependencies.scheduler.cancel(self._timer_handle)
            self._timer_handle = None

    def _on_timer(self, generation: int) -> None:
        with self._lock:
            if generation != self._timer_generation or self._active is None:
                return
            self._timer_handle = None
            self._expire_if_due_locked(self._dependencies.clock())

    def _expire_if_due_locked(self, now: float) -> None:
        active = self._active
        if active is None:
            return

        safety = self._safety_refusal_locked()
        if safety is not None:
            return

        if handback.hand_moved_since(active.handback, self._dependencies.pointer, clock=self._dependencies.clock):
            self._abandon_locked()
            return

        if not is_in_front(self._dependencies.reader, int(active.target.pid)):
            if is_in_front(self._dependencies.reader, int(active.handback.user_pid)):
                self._release_active_locked(allow_handback=True, should_close=True)
            else:
                self._abandon_locked()
            return

        total_expired = self._total_deadline_in_seconds is not None and now >= self._total_deadline_in_seconds
        idle_expired = now >= active.last_activity_in_seconds + self._policy.idle_limit_in_seconds
        if not total_expired and not idle_expired:
            self._schedule_timer_locked(now)
            return

        if total_expired:
            self._expire_total_locked()
            return
        self._release_active_locked(allow_handback=True, should_close=False)

    def _expire_total_locked(self) -> None:
        self._release_active_locked(allow_handback=True, should_close=True)
        self._expired = True
        self._closed = True
        self._total_deadline_in_seconds = None

    def _release_active_locked(self, allow_handback: bool, should_close: bool) -> None:
        active = self._active
        self._active = None
        self._cancel_timer_locked()
        if should_close:
            self._closed = True
            self._total_deadline_in_seconds = None
        if active is not None and allow_handback:
            self._give_back_locked(active.handback)

    def _give_back_locked(self, taken: Handback) -> None:
        if self._dependencies.should_stop() or self._dependencies.is_input_uncertain():
            return
        if handback.hand_moved_since(taken, self._dependencies.pointer, clock=self._dependencies.clock):
            return
        handback.give_back(self._dependencies.reader, taken, self._dependencies.pointer,
                           clock=self._dependencies.clock)

    def _abandon_locked(self) -> None:
        self._active = None
        self._cancel_timer_locked()
        self._closed = True
        self._total_deadline_in_seconds = None

    @staticmethod
    def _same_target(active: Target, requested: Target) -> bool:
        return (int(active.pid) == int(requested.pid)
                and active.window_number is not None
                and active.window_number == requested.window_number)

    @staticmethod
    def _refused(refusal: FocusRefusal) -> FocusDecision:
        return FocusDecision(is_allowed=False, refusal=refusal)
