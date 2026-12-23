from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING

from ..actions import Action
from ..binding import Binding
from ..snapshot import Snapshot
from ..longtask import MAX_REPEATS, MOST_STEPS, RECENT_ACTIONS
from ..loops import counted_times, is_looping, repeats_in_a_row, requested_key_repetitions, skips_loop_check
from ..look import Picture, always
from ..rows import is_forward_scroll
from . import edits, readouts
from .answered import Answers
from .cycles import CYCLE, PlaceClicks, repeated_cycle
from .effectmark import Ran, mark_no_effect, tell_effect, tell_switched, unmark_no_effect
from .fingerprint import screen_fingerprint
from .goals import Goal, Outcome, is_rejected
from .identity import Identities, readback_origin
from .messages import ALREADY_IN_FRONT, CHANGED_ELSEWHERE, CHANGES_SCREEN, COUNTER_CHANGED, DOCUMENT_APPEARED
from .messages import GOAL_PENDING, NO_EFFECT, REJECTED, STUCK, UNKNOWN, UNOBSERVABLE, UNVERIFIED
from .misses import Misses, enough_times, hold_back
from .roundtrip import RoundTrips
from .screen import Screen
from .stagnation import calm, is_requested_repeat
from .traces import Gesture

if TYPE_CHECKING:
    from ..session import Report


class Progress:
    def __init__(self, report: Report, history: list[str], goal: Goal | None) -> None:
        self.report, self.history = report, history
        self.goal, self._possible_goal = (None, goal) if goal and goal.may_name_a_place else (goal, None)
        self.reached = self.judge_objection_standing = self.on_watch = False
        self.current: Screen | None = None
        self._last = self._unseen = None     # the step to judge, and the one read whose picture is still to come
        self._ran, self._answers = Ran(), Answers()
        self.gesture: Gesture | None = None
        self._entry = self._marked = None
        self._origin: Screen | None = None
        self._counter: int | None = None
        self._delayed = self._can_confirm = self._has_sent_timed = False
        self._confirmation: tuple[int, Binding] | None = None
        self._counter_origin: tuple[int, Binding] | None = None
        self._pending_edits: list[edits.ControlEdit] = []
        self.observed: set[int] = set()
        self._identities, self._clicks, self.trips = Identities(), PlaceClicks(), RoundTrips(report.transcript)
        self._readouts: readouts.Readouts | None = None
        self.has_new_effect = self.needs_final_scroll = self.asked_to_act = self.saw_effect = False
        self._attempts: deque[tuple[int, int]] = deque(maxlen=MOST_STEPS)
        self._feedback, self._challenged, self._follows_unseen, self._moved_elsewhere = "", False, False, False
        self._misses, self.cycle_steps, self._goal_reminders, self._no_effect_run = Misses(), 0, 0, 0

    @property
    def ineffective_run(self) -> int:
        """How many steps in a row ran and left the screen unchanged, in every place it shows."""
        return 0 if self._moved_elsewhere else self._no_effect_run

    @property
    def awaiting_effect(self) -> bool:
        """Whether a final observation is needed even if no planner turns remain."""
        return self._last is not None or self.goal is not None or self._delayed or self._has_sent_timed

    @property
    def has_pending_edits(self) -> bool:
        """Whether a native edit still awaits its readback."""
        return bool(self._pending_edits)

    @property
    def needs_fresh_read(self) -> bool:
        """A delayed observation cannot rely on the cached unchanged screen."""
        return self._delayed

    def confirm_target(self, snapshot: Snapshot, *, retry: bool = False) -> bool:
        """Recheck a pending counter or edit, retaining the deadline after an unrelated notice."""
        pending = self._can_confirm or (retry and self._feedback == NO_EFFECT)
        if not pending or (origin := readback_origin(snapshot)) is None:
            return False

        self._confirmation = origin
        self._can_confirm, self._delayed = False, True
        return True

    def expect_delayed_effect(self) -> bool:
        """Recheck an observed but unchanged screen once after a wait."""
        self._delayed = self._feedback == NO_EFFECT and self._last is None
        return self._delayed

    def observe(self, snapshot: Snapshot, picture: Picture | None = None) -> bool:
        """Return whether it is safe to continue on this screen."""
        self.needs_final_scroll = False
        expected, self._confirmation = self._confirmation or self._counter_origin, None
        if expected is not None and expected != readback_origin(snapshot):
            self.report.error = UNVERIFIED
            return False

        self.goal = self.goal or (self._possible_goal and self._possible_goal.when_shown(snapshot))
        if self.goal and self.goal.document_scroll:
            snapshot = self.goal.document_view(snapshot)

        after = Screen.read(calmed := calm(snapshot), picture)
        action, before, self._last = self._last, self.current, None
        self.cycle_steps = self.trips.observe(calmed, after, is_after_step=action is not None, uncalmed=snapshot)
        self.current, counter_result, previous_counter = after, None, self._counter
        if self.goal and self.goal.counter:
            counter_result, self._counter = self.goal.counter_result(snapshot)
        self._pending_edits = [edit for edit in self._pending_edits if not edit.appears(snapshot)]
        if before and (action or self._feedback in {NO_EFFECT, UNKNOWN}):
            change = (self._origin or before).change(after, self.gesture)
            if change:
                self._origin = self.gesture = None
            self.current = after.compared_with(before, change)
            if (not change and action and action.verb == "key" and action.text in ("cmd+n", "command+n")
                    and before.window_handle is not None and not before.named_native_window and after.named_native_window):
                change = DOCUMENT_APPEARED
            if previous_counter is not None and self._counter is not None:
                change = COUNTER_CHANGED if previous_counter != self._counter else ""
            if edits.shown(self._pending_edits, snapshot) or (change and self._readouts and self._readouts.target_unchanged(snapshot)):
                change = ""
            if not action and change and self._feedback == NO_EFFECT:
                self.report.no_effect_steps -= 1
            if not change and action is not None and action.verb in ("open_app", "open_url"):
                change = ALREADY_IN_FRONT
            if action or change:
                self._observe_change(before, change, snapshot)
                self._ran.keep_receipt(CHANGED_ELSEWHERE if self._moved_elsewhere else self._feedback or change, snapshot)
        tell_switched(self.history, self._ran, snapshot)
        self._answers.read(self.history, self._ran, snapshot)

        fingerprint = self._fingerprint()
        is_timed, self._has_sent_timed = self._has_sent_timed, False
        pending, self._delayed = action is not None or self._delayed or is_timed, False
        self._can_confirm = bool(action and self._feedback == NO_EFFECT and self._no_effect_run == 1
                                 and (self._counter is not None or self._pending_edits))
        is_new = is_timed or fingerprint not in self.observed and not self.trips.is_going_round
        self.has_new_effect = pending and not self._feedback and is_new
        self.saw_effect = self.saw_effect or self.has_new_effect
        self.observed.add(fingerprint)

        if self.goal is not None and not self._pending_edits and not self._still_pending(snapshot, action, counter_result):
            return False
        step = action or self._unseen
        self._unseen = step if before and before.pixels and not after.pixels else None
        if step and not self.report.error and (self._feedback or not is_new):
            return self._check_cycle(step)

        return not self.report.error

    def _still_pending(self, snapshot: Snapshot, action: Action | None, counter_result: Outcome | None) -> bool:
        outcome = counter_result or self.goal.inspect(snapshot, action)
        if (self.goal.ends_at_list_end or self.goal.traverses_list) and is_forward_scroll(action):
            self.needs_final_scroll = self.goal.traversal.needs_final_scroll
        if outcome == Outcome.UNKNOWN:
            self.report.error = UNOBSERVABLE
        if outcome == Outcome.REACHED:
            self.reached = True
            self.report.finished = True

        return outcome == Outcome.PENDING

    def _observe_change(self, before: Screen, change: str, snapshot: Snapshot) -> None:
        entry, self._entry, self._moved_elsewhere = self._entry, None, False
        if change and is_rejected(snapshot):
            self._feedback, self._no_effect_run = REJECTED, 0
        elif change:
            unmark_no_effect(self.history, self._marked)
            tell_effect(self.history, self._marked if entry is None else entry, self._ran, snapshot)
            self._marked, self._feedback, self._challenged, self._no_effect_run = None, "", False, 0
            self.history.append(change)
            return
        elif before.pixels and not self.current.pixels and (self.gesture is not None or not always()):
            # A gesture can only be judged by seeing it: without a new picture this is no evidence.
            self.report.error = UNVERIFIED
            return
        elif before.observable or before.pixels:
            self._feedback = NO_EFFECT
            self._no_effect_run += 1
            self.report.no_effect_steps += 1
            self._moved_elsewhere = self.gesture is not None and before.differs(self.current)
            self._marked = None if self._moved_elsewhere else mark_no_effect(self.history, entry)
        else:
            self._feedback, self._no_effect_run = UNKNOWN, 0

        self.history.append(CHANGED_ELSEWHERE if self._moved_elsewhere else self._feedback)

    def planning(self, sees_content: bool = False) -> list[str]:
        """Count a replan shown the failed step as the corrective turn, and give what it has to be told."""
        self._challenged = self._challenged or bool(self._feedback)
        self.current = self.current and self.current.without_older_picture()

        return [*self._clicks.notes(self._fingerprint()), *self.trips.notes(sees_content=sees_content)] if self.current else []

    def can_run(self, action: Action, snapshot: Snapshot | None = None) -> bool:
        """Stop loops and ask which readout matters before repeating an ambiguous press."""
        if not self.current or action.verb not in CHANGES_SCREEN or skips_loop_check(action.verb, action.text):
            return True

        operation = self._identities.action(action, snapshot)
        if self._readouts and self._attempts and self._attempts[-1][0] == operation:
            if self._readouts.ambiguous(readouts.read(snapshot, action, self.report.transcript)):
                self.report.error = UNVERIFIED
                self.report.tell(readouts.question(self.report.lang))
                return False

        in_vain = 0 if self.on_watch else min(self.ineffective_run, repeats_in_a_row(self._attempts, operation))
        if in_vain >= enough_times(self.report) and (held := hold_back(action, self.history)):
            return held >= MAX_REPEATS and self._halt(action)
        if self._last is None and is_looping(list(self._attempts), operation, self._fingerprint(), action,
                                             self.history, self.report):
            return self._halt(action, RECENT_ACTIONS)
        return True

    def sent(self, action: Action) -> None:
        """Note a timed line: what a window that moves by itself shows next says nothing of what one line did to it."""
        self._misses.clear(action.line())
        self.judge_objection_standing, self._has_sent_timed = False, True

    def applied(self, action: Action, snapshot: Snapshot | None = None, entry: int | None = None) -> None:
        """Record the initial state until the action's result can be observed, and the history entry that shows it."""
        self.judge_objection_standing = False
        self._misses.clear(action.line())
        if not self.current or action.verb not in CHANGES_SCREEN:
            return

        if snapshot is not None and not snapshot.context_menu:
            self._pending_edits = edits.shown(self._pending_edits, snapshot)
        if snapshot is not None and (edit := edits.build(action, snapshot)) is not None:
            others = (prior for prior in self._pending_edits if (prior.pid, prior.handle) != (edit.pid, edit.handle))
            self._pending_edits = [*others, edit]

        counting = self._counter is not None and action.verb in {"press", "drag", "key"}
        self._counter_origin = readback_origin(snapshot) if counting else None
        self._readouts = None if self.goal else readouts.read(snapshot, action, self.report.transcript)
        self.gesture = detail.surface.gesture(action) if (detail := self.current.detail) else None
        self._origin = self.current if self.gesture else None
        self._follows_unseen = self._last is not None       # the step before waits for a picture to be judged
        self._last, self._entry, self._marked, self._goal_reminders = action, entry, None, 0
        self._ran = self._ran.then(action, snapshot, entry, self.report.actions)
        attempt = self._identities.action(action, snapshot), self._fingerprint()
        self._attempts.extend([attempt] * counted_times(action, self.report))
        self.trips.add(action, snapshot, self.history, entry)
        self._clicks.add(action, snapshot, self._fingerprint())

    def forget(self) -> None:
        """Reset the loop counters and the effects seen so far, keeping the last unverified one."""
        self._attempts.clear()
        self.trips.forget()
        self._challenged, self.saw_effect, self._no_effect_run, self._marked = False, False, 0, None

    def goes_on_watch(self) -> None:
        """Let the planner say when the task ends: the text its request names may be only what it waits for."""
        self.on_watch, self.goal, self._possible_goal = True, None, None

    def missed(self, action: Action) -> bool:
        """Count a line that failed or went stale, False the third time in a row. On watch more may go stale."""
        return self._misses.may_go_on(action.line(), self.report.actions if self.on_watch else ()) or self._halt(action)

    def _check_cycle(self, action: Action) -> bool:
        attempts = list(self._attempts)
        requested = is_requested_repeat(attempts, action, self.report)
        is_without_effect = bool(self._pending_edits or self.gesture) and self._no_effect_run >= MAX_REPEATS
        cycle = repeated_cycle(attempts, self._fingerprint(), is_without_effect)
        if cycle.halts and not requested and (self._challenged or not self._follows_unseen):
            return self._halt(action, cycle.width * MAX_REPEATS)

        if cycle.width is not None and not requested:
            self.cycle_steps = cycle.width * 2
            self.history.append(CYCLE.format(width=cycle.width, count=2))
        return True

    def _fingerprint(self) -> int:
        return screen_fingerprint(self.current, self._counter, self._identities)

    def _halt(self, action: Action, steps: int = 0) -> bool:
        goes_on = not requested_key_repetitions(action, self.report) and self.trips.waits_between(steps)
        if not goes_on:
            self.report.repeated, self.report.error = action.line(), STUCK
        return goes_on

    def request_finish(self) -> bool:
        """Allow one corrective turn when a planner declares an unverified success."""
        if not self._feedback and not self.awaiting_effect and not self._pending_edits:
            self.report.finished = True
            return False

        is_goal_missing = self.goal is not None and bool(self.goal.target) and not self.reached
        if is_goal_missing and self._goal_reminders < MAX_REPEATS:
            self._goal_reminders += 1
            self.history.append(GOAL_PENDING.format(target=self.goal.target))
            return True

        if is_goal_missing or self._challenged or self._feedback == UNKNOWN:
            self.report.error = UNVERIFIED
            return False

        self._challenged = True
        self.history.append("The requested effect is unverified. Inspect the result before declaring success.")
        return True
