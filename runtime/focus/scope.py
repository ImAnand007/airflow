from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace

from .. import handback
from ..handback import Handback
from ..target import Target
from .enums import FocusRefusal
from .lifecycle import BorrowLifecycle
from .schema import ActiveBorrow, FocusDecision, FocusDependencies, FocusPolicy
from .window import is_in_front, window_refusal


class FocusScope(BorrowLifecycle):
    def __init__(self, dependencies: FocusDependencies, policy: FocusPolicy = FocusPolicy()) -> None:
        """Borrow the front for adjacent operations on one exact window, then give it back safely."""
        self._dependencies = dependencies
        self._policy = policy
        self._lock = threading.RLock()
        self._active: ActiveBorrow | None = None
        self._total_deadline_in_seconds: float | None = None
        self._closed = False
        self._expired = False
        self._held_actions = 0
        self._timer_handle: object | None = None
        self._timer_generation = 0

    @property
    def is_active(self) -> bool:
        """Whether a borrow is held now."""
        with self._lock:
            return self._active is not None

    def __enter__(self) -> FocusScope:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    @contextmanager
    def using(self, target: Target) -> Iterator[FocusDecision]:
        """Validate or borrow the front for one action, holding the dispatch lock across the body."""
        with self._lock:
            decision = self._allow_locked(target)
            if not decision.is_allowed:
                yield decision
                return
            self._held_actions += 1
            try:
                yield decision
            finally:
                self._held_actions -= 1
                self._finish_activity_locked()

    def close(self) -> None:
        """Give the front back once and end this sequence."""
        with self._lock:
            self._closed = True
            self._total_deadline_in_seconds = None
            self._release_active_locked(allow_handback=True, should_close=True)

    def _allow_locked(self, target: Target) -> FocusDecision:
        if self._expired:
            return self._refused(FocusRefusal.EXPIRED)

        safety = self._safety_refusal_locked()
        if safety is not None:
            return self._refused(safety)

        if self._closed:
            return self._refused(FocusRefusal.CLOSED)

        if self._past_total_limit_locked(self._dependencies.clock()):
            self._expire_total_locked()
            return self._refused(FocusRefusal.EXPIRED)

        if self._active is not None:
            decision = self._reuse_or_switch_locked(self._active, target)
            if decision is not None:
                return decision

        return self._acquire_locked(target)

    def _reuse_or_switch_locked(self, active: ActiveBorrow, target: Target) -> FocusDecision | None:
        refusal = self._validate_active_locked(active)
        if refusal is not None:
            return self._refused(refusal)

        safety = self._safety_refusal_locked()
        if safety is not None:
            return self._refused(safety)

        current = self._active
        if current is None:
            return None

        now = self._dependencies.clock()
        if self._past_total_limit_locked(now):
            self._expire_total_locked()
            return self._refused(FocusRefusal.EXPIRED)

        same_target = self._same_target(current.target, target)
        if not same_target and self._held_actions > 0:
            return self._refused(FocusRefusal.WINDOW_CHANGED)

        is_idle = now >= current.last_activity_in_seconds + self._policy.idle_limit_in_seconds
        if same_target and (self._held_actions > 0 or not is_idle):
            self._active = replace(current, last_activity_in_seconds=now)
            self._schedule_timer_locked(now)
            return FocusDecision(is_allowed=True, is_reused=True)

        self._release_active_locked(allow_handback=True, should_close=False)
        return None

    def _acquire_locked(self, target: Target) -> FocusDecision:
        refusal = window_refusal(self._dependencies.reader, target)
        if refusal is not None:
            return self._refused(refusal)

        taken = handback.remember(self._dependencies.reader, int(target.pid), self._dependencies.pointer,
                                  clock=self._dependencies.clock)
        if taken is None:
            return self._refused(FocusRefusal.NO_HANDBACK)

        return self._activate_locked(target, taken)

    def _activate_locked(self, target: Target, taken: Handback) -> FocusDecision:
        refusal = self._activation_guard_locked(taken)
        if refusal is not None:
            return self._refused(refusal)

        if not target.bring_forward(self._dependencies.reader):
            return self._activation_failed_locked(taken)

        refusal = self._activation_guard_locked(taken)
        if refusal is not None:
            return self._refused(refusal)

        return self._confirm_borrow_locked(target, taken)

    def _activation_guard_locked(self, taken: Handback) -> FocusRefusal | None:
        safety = self._safety_refusal_locked()
        if safety is not None:
            return safety
        if handback.hand_moved_since(taken, self._dependencies.pointer, clock=self._dependencies.clock):
            self._abandon_locked()
            return FocusRefusal.USER_TAKEOVER
        return None

    def _activation_failed_locked(self, taken: Handback) -> FocusDecision:
        if is_in_front(self._dependencies.reader, int(taken.target_pid)):
            self._give_back_locked(taken)
        return self._refused(FocusRefusal.ACTIVATION_FAILED)

    def _confirm_borrow_locked(self, target: Target, taken: Handback) -> FocusDecision:
        refusal = window_refusal(self._dependencies.reader, target)
        if refusal is not None:
            self._abandon_locked()
            return self._refused(refusal)

        refusal = self._activation_guard_locked(taken)
        if refusal is not None:
            return self._refused(refusal)

        if not is_in_front(self._dependencies.reader, int(target.pid)):
            self._abandon_locked()
            return self._refused(FocusRefusal.ACTIVATION_FAILED)

        refusal = self._activation_guard_locked(taken)
        if refusal is not None:
            return self._refused(refusal)

        now = self._dependencies.clock()
        if self._total_deadline_in_seconds is None:
            self._total_deadline_in_seconds = now + self._policy.total_limit_in_seconds
        if self._past_total_limit_locked(now):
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

        if self._validate_active_locked(active) is not None:
            return

        safety = self._safety_refusal_locked()
        if safety is not None:
            return

        now = self._dependencies.clock()
        if self._past_total_limit_locked(now):
            self._expire_total_locked()
            return

        current = self._active
        if current is None:
            return

        self._active = replace(current, last_activity_in_seconds=now)
        self._schedule_timer_locked(now)

    @staticmethod
    def _same_target(active: Target, requested: Target) -> bool:
        return (int(active.pid) == int(requested.pid)
                and active.window_number is not None
                and active.window_number == requested.window_number)

    @staticmethod
    def _refused(refusal: FocusRefusal) -> FocusDecision:
        return FocusDecision(is_allowed=False, refusal=refusal)
