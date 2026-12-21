from __future__ import annotations

from .. import handback
from ..handback import Handback
from ..target import Target
from .enums import FocusRefusal
from .schema import ActiveBorrow, FocusDependencies, FocusPolicy
from .window import is_in_front, window_refusal


class BorrowLifecycle:
    _dependencies: FocusDependencies
    _policy: FocusPolicy
    _active: ActiveBorrow | None
    _total_deadline_in_seconds: float | None
    _held_actions: int
    _closed: bool
    _expired: bool
    _timer_handle: object | None
    _timer_generation: int

    def _safety_refusal_locked(self) -> FocusRefusal | None:
        if self._dependencies.should_stop():
            self._abandon_locked()
            return FocusRefusal.STOPPED
        if self._dependencies.is_input_uncertain():
            self._abandon_locked()
            return FocusRefusal.INPUT_UNCERTAIN
        return None

    def _past_total_limit_locked(self, now: float) -> bool:
        return self._total_deadline_in_seconds is not None and now >= self._total_deadline_in_seconds

    def _deadline_refusal_locked(self) -> FocusRefusal | None:
        if not self._past_total_limit_locked(self._dependencies.clock()):
            return None
        if not self._held_actions:
            self._expire_total_locked()
        return FocusRefusal.EXPIRED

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
            self._expire_if_due_locked()

    def _expire_if_due_locked(self) -> None:
        active = self._active
        if active is None:
            return
        if self._validate_active_locked(active) is not None:
            return

        current = self._active
        if current is None:
            return

        now = self._dependencies.clock()
        total_expired = self._past_total_limit_locked(now)
        idle_expired = now >= current.last_activity_in_seconds + self._policy.idle_limit_in_seconds
        if not total_expired and not idle_expired:
            self._schedule_timer_locked(now)
            return
        if total_expired:
            self._expire_total_locked()
            return
        self._expire_total_locked()

    def _expire_total_locked(self) -> None:
        self._release_active_locked()
        self._expired = True
        self._closed = True
        self._total_deadline_in_seconds = None

    def _release_active_locked(self) -> None:
        active = self._active
        self._active = None
        self._cancel_timer_locked()
        self._closed = True
        self._total_deadline_in_seconds = None
        if active is not None:
            self._give_back_locked(active.target, active.handback)

    def _give_back_locked(self, target: Target, taken: Handback) -> None:
        if not self._handback_guard_locked(target, taken):
            return
        if window_refusal(self._dependencies.reader, target) is not None:
            return
        if not self._handback_guard_locked(target, taken):
            return
        handback.give_back(self._dependencies.reader, taken, self._dependencies.pointer,
                           clock=self._dependencies.clock,
                           should_stop=self._dependencies.should_stop,
                           is_input_uncertain=self._dependencies.is_input_uncertain,
                           can_restore=lambda: self._can_restore_locked(target, taken))

    def _can_restore_locked(self, target: Target, taken: Handback) -> bool:
        if window_refusal(self._dependencies.reader, target) is not None:
            return False
        return self._handback_guard_locked(target, taken)

    def _handback_guard_locked(self, target: Target, taken: Handback) -> bool:
        if self._dependencies.should_stop() or self._dependencies.is_input_uncertain():
            return False
        if handback.hand_moved_since(taken, self._dependencies.pointer, clock=self._dependencies.clock):
            return False
        return is_in_front(self._dependencies.reader, int(target.pid))

    def _active_guard_locked(self, active: ActiveBorrow) -> FocusRefusal | None:
        safety = self._safety_refusal_locked()
        if safety is not None:
            return safety
        if handback.hand_moved_since(active.handback, self._dependencies.pointer, clock=self._dependencies.clock):
            self._abandon_locked()
            return FocusRefusal.USER_TAKEOVER
        if not is_in_front(self._dependencies.reader, int(active.target.pid)):
            refusal = (FocusRefusal.FOCUS_LOST
                       if is_in_front(self._dependencies.reader, int(active.handback.user_pid))
                       else FocusRefusal.THIRD_APP)
            self._abandon_locked()
            return refusal
        return None

    def _active_boundary_refusal_locked(self, active: ActiveBorrow) -> FocusRefusal | None:
        refusal = self._active_guard_locked(active)
        if refusal is not None:
            return refusal
        return self._deadline_refusal_locked()

    def _validate_active_locked(self, active: ActiveBorrow) -> FocusRefusal | None:
        refusal = self._active_guard_locked(active)
        if refusal is not None:
            return refusal
        refusal = window_refusal(self._dependencies.reader, active.target)
        if refusal is not None:
            self._abandon_locked()
            return refusal
        return self._active_boundary_refusal_locked(active)

    def _abandon_locked(self) -> None:
        self._active = None
        self._cancel_timer_locked()
        self._closed = True
        self._total_deadline_in_seconds = None
