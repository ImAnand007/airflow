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
                if not self._held_actions:
                    self._finish_activity_locked()

    def close(self) -> None:
        """Give the front back once and end this sequence."""
        with self._lock:
            self._closed = True
            self._total_deadline_in_seconds = None
            self._release_active_locked()

    def _allow_locked(self, target: Target) -> FocusDecision:
        if self._expired:
            return self._refused(FocusRefusal.EXPIRED)

        safety = self._safety_refusal_locked()
        if safety is not None:
            return self._refused(safety)

        if self._closed:
            return self._refused(FocusRefusal.CLOSED)

        deadline = self._deadline_refusal_locked()
        if deadline is not None:
            return self._refused(deadline)

        if self._active is not None:
            decision = self._reuse_or_switch_locked(self._active, target)
            if decision is not None:
                return decision

        return self._acquire_locked(target)

    def _reuse_or_switch_locked(self, active: ActiveBorrow, target: Target) -> FocusDecision | None:
        refusal = self._validate_active_locked(active)
        if refusal is not None:
            return self._refused(refusal)

        current = self._active
        if current is None:
            return None

        same_target = self._same_target(current.target, target)
        if not same_target and self._held_actions > 0:
            return self._refused(FocusRefusal.WINDOW_CHANGED)

        now = self._dependencies.clock()
        if self._past_total_limit_locked(now):
            self._expire_total_locked()
            return self._refused(FocusRefusal.EXPIRED)

        is_idle = now >= current.last_activity_in_seconds + self._policy.idle_limit_in_seconds
        if same_target and (self._held_actions > 0 or not is_idle):
            refusal = self._active_boundary_refusal_locked(current)
            if refusal is not None:
                return self._refused(refusal)
            updated_now = self._dependencies.clock()
            if self._past_total_limit_locked(updated_now):
                self._expire_total_locked()
                return self._refused(FocusRefusal.EXPIRED)
            self._active = replace(current, last_activity_in_seconds=updated_now)
            self._schedule_timer_locked(updated_now)
            return FocusDecision(is_allowed=True, is_reused=True)

        self._expire_total_locked()
        return self._refused(FocusRefusal.EXPIRED if is_idle else FocusRefusal.WINDOW_CHANGED)

    def _acquire_locked(self, target: Target) -> FocusDecision:
        refusal = window_refusal(self._dependencies.reader, target)
        if refusal is not None:
            return self._refused(refusal)

        taken = handback.remember(self._dependencies.reader, int(target.pid), self._dependencies.pointer,
                                  clock=self._dependencies.clock)
        if taken is None:
            return self._refused(FocusRefusal.NO_HANDBACK)

        expected = self._policy.expected_front_pid
        if expected is not None and taken.user_pid != expected:
            self._abandon_locked()
            return self._refused(FocusRefusal.USER_TAKEOVER)

        return self._activate_locked(target, taken)

    def _activate_locked(self, target: Target, taken: Handback) -> FocusDecision:
        if self._total_deadline_in_seconds is None:
            self._total_deadline_in_seconds = self._dependencies.clock() + self._policy.total_limit_in_seconds

        refusal = window_refusal(self._dependencies.reader, target)
        if refusal is not None:
            return self._refused(refusal)

        refusal = self._pre_activation_guard_locked(taken)
        if refusal is not None:
            return self._refused(refusal)

        deadline = self._deadline_refusal_locked()
        if deadline is not None:
            return self._refused(deadline)

        def can_activate() -> bool:
            if window_refusal(self._dependencies.reader, target) is not None:
                return False
            if self._pre_activation_guard_locked(taken) is not None:
                return False
            return not self._past_total_limit_locked(self._dependencies.clock())

        remaining = self._total_deadline_in_seconds - self._dependencies.clock()
        if not target.bring_forward(self._dependencies.reader, min(1.0, remaining), can_activate=can_activate):
            return self._activation_failed_locked(target, taken)

        return self._confirm_borrow_locked(target, taken)

    def _pre_activation_guard_locked(self, taken: Handback) -> FocusRefusal | None:
        safety = self._safety_refusal_locked()
        if safety is not None:
            return safety
        if handback.hand_moved_since(taken, self._dependencies.pointer, clock=self._dependencies.clock):
            self._abandon_locked()
            return FocusRefusal.USER_TAKEOVER
        if not is_in_front(self._dependencies.reader, int(taken.user_pid)):
            self._abandon_locked()
            return FocusRefusal.THIRD_APP
        return None

    def _activation_failed_locked(self, target: Target, taken: Handback) -> FocusDecision:
        self._give_back_locked(target, taken)
        return self._refused(FocusRefusal.ACTIVATION_FAILED)

    def _confirm_borrow_locked(self, target: Target, taken: Handback) -> FocusDecision:
        refusal = window_refusal(self._dependencies.reader, target)
        if refusal is not None:
            self._abandon_locked()
            return self._refused(refusal)

        refusal = self._confirmation_guard_locked(target, taken)
        if refusal is not None:
            return self._refused(refusal)

        now = self._dependencies.clock()
        if self._past_total_limit_locked(now):
            self._give_back_locked(target, taken)
            self._expire_total_locked()
            return self._refused(FocusRefusal.EXPIRED)

        self._active = ActiveBorrow(target=target, handback=taken, last_activity_in_seconds=now)
        self._schedule_timer_locked(now)
        return FocusDecision(is_allowed=True)

    def _confirmation_guard_locked(self, target: Target, taken: Handback) -> FocusRefusal | None:
        safety = self._safety_refusal_locked()
        if safety is not None:
            return safety
        if handback.hand_moved_since(taken, self._dependencies.pointer, clock=self._dependencies.clock):
            self._abandon_locked()
            return FocusRefusal.USER_TAKEOVER
        if not is_in_front(self._dependencies.reader, int(target.pid)):
            self._abandon_locked()
            return FocusRefusal.ACTIVATION_FAILED
        return None

    def _finish_activity_locked(self) -> None:
        active = self._active
        if active is None:
            return
        if self._validate_active_locked(active) is not None:
            return

        current = self._active
        if current is None:
            return

        now = self._dependencies.clock()
        if self._past_total_limit_locked(now):
            self._expire_total_locked()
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
