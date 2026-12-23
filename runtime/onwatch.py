from __future__ import annotations

import re
from math import inf
from typing import TYPE_CHECKING

from .awaited import hint
from .deadline import Deadline
from .longtask import WAIT_CEILING_SECONDS, Budget
from .sightings import Sightings
from .watchadvice import QUIET_SECONDS, Advice, WatchNote

if TYPE_CHECKING:
    from .actions import Action
    from .progress.tracker import Progress
    from .session_types import Report
    from .snapshot import Snapshot

NOT_YET = ("You are on watch for what you said you wait for. If it has not happened and still can, reply only wait. If it "
           "happened, do what was asked for it now. If all is done or it can no longer happen, say it again to end.")
TURN_READ = "turn"
QUICK_READ = "quick"
NEVER = inf
NO_BACKOFF = 1.0
CLOCK_SECONDS = 5.0
LOOKS_AT_FLICKERS = 4       # in a row: over 40 recorded tasks nobody acted after more of them with nothing new

_HOUR = re.compile(r"\b\d{1,2}:\d{2}\b")


class Watch:
    def __init__(self, budget: Budget, progress: Progress | None) -> None:
        """Keep a task alive from the planner's own `wait "something"` until a done or an answer after it.

        Args:
            budget: The allowance of the task, which a watch lets last as long as its time and cost do.
            progress: The state of the task, or None for one that may not go on for longer than its first turns.
        """
        self.budget, self.progress = budget, progress
        self.is_on = self.was_reminded = False
        self._is_declared = False            # nothing was done on the Mac since the planner said what it waits for
        self._owes_a_reminder = self._has_waited = self._was_sent_back = False
        self._early_answer = ""
        self._news_shown = self._news_told = 0         # a round that only looks again shows the news to nobody
        self._flickers_shown = self._flickers_told = 0
        self._looks_with_nothing_new, self._looked_at_s = 0, budget.clock()
        self._is_quiet = False
        self._sightings = Sightings(budget.clock)
        self._advice = Advice(budget.clock)
        self._deadline = Deadline(budget.clock)

    def waits(self, action: Action, snapshot: Snapshot, *, has_acted: bool) -> bool:
        """Take in a wait of the planner, which goes on watch when it says what it waits for, or at which place.

        A planner that was not told of the watch only names what loads, so its wait stays a short one.

        Args:
            action: The line of the wait.
            snapshot: The screen the reply was planned on.
            has_acted: Whether something was done on the Mac before it in the same reply.

        Returns:
            Whether the watch starts here.
        """
        progress = self.progress
        if progress is None:
            return False

        says_what = bool(action.awaited) or action.is_trap
        starts = says_what and not self.is_on and self._was_told_how(progress.report)
        if not (self.is_on or starts):
            return False
        if starts:
            self._begin(f"{progress.report.transcript} {action.awaited}")
            progress.goes_on_watch()
        progress.trips.is_left_for_a_wait = True

        if has_acted:
            self._acted(before_the_watch=starts)
        self.saw(snapshot)
        if says_what and not self._is_declared:
            progress.history.extend((action.line(),) if action.awaited else ())       # a wait for a place is told as it ends
            self._is_declared = True

        progress.report.tell("")             # told before what is awaited happened, so it is not how the task ends
        self._has_waited = not action.is_trap      # the line behind a place runs in the same reply, and ends the wait
        self._owes_a_reminder, self.was_reminded = self._is_declared, False

        return starts

    def saw(self, snapshot: Snapshot, reader: str = TURN_READ) -> None:
        """Remember what one more read of the screen shows."""
        if self.is_on:
            self._sightings.see(reader, snapshot)
            self._deadline.see(snapshot.texts)

    def notes(self) -> list[str]:
        """How long the watch has lasted, what came and went and what to do in it, for the planner's next turn."""
        if not self.is_on:
            return []

        note = "\n".join(filter(None, (self._sightings.note(), self._deadline.note())))

        advice = self._advice.current(self._sightings.quiet_seconds())
        has_to_decide = self._has_to_decide(advice)
        self._is_quiet = self._is_declared and not has_to_decide

        return [WatchNote(note, advice, is_quiet=self._is_quiet)]

    def sends_back_done(self, *, has_acted: bool) -> bool:
        """Whether a done right after the planner's own wait gets a reminder, once for each wait, before it counts.

        Args:
            has_acted: Whether something was done on the Mac before it in the same reply, which ends the wait.
        """
        self._was_sent_back = not has_acted and self._reminds()

        return self._was_sent_back

    def round_goes_on(self, *, ran_an_action: bool, has_only_told: bool) -> bool:
        """Whether a round that ended the task too early is followed by another, with the reminder in its history.

        Args:
            ran_an_action: Whether something was done on the Mac in the round.
            has_only_told: Whether all the round did was to give an answer.
        """
        has_waited, self._has_waited = self._has_waited, False
        was_sent_back, self._was_sent_back = self._was_sent_back, False
        self._advice.told()
        self._news_told, self._flickers_told = self._news_shown, self._flickers_shown
        if not self._is_quiet:
            self._looks_with_nothing_new, self._looked_at_s = self._looks_with_nothing_new + 1, self.budget.clock()
        if ran_an_action and not has_waited:
            self._acted()

        return was_sent_back or (has_only_told and self._reminds())

    def _has_to_decide(self, advice: str) -> bool:
        """Whether the turn brings something new; texts that only flicker are decided on a few times, then now and then."""
        self._news_shown, self._flickers_shown = self._sightings.news_count, self._sightings.flicker_count
        if self._news_shown > self._news_told or self.was_reminded or advice:
            self._looks_with_nothing_new = 0
            return True

        is_due = self.budget.clock() - self._looked_at_s >= QUIET_SECONDS
        return self._flickers_shown > self._flickers_told and (is_due or self._looks_with_nothing_new < LOOKS_AT_FLICKERS)

    def _begin(self, said: str) -> None:
        self.is_on = True
        self._sightings.begin()
        self._deadline.begin(said)
        limits = self.budget.limits
        ceiling = float(limits.get("wait_ceiling_s", WAIT_CEILING_SECONDS))
        if _HOUR.search(said):
            ceiling = min(ceiling, float(limits.get("watch_clock_s", CLOCK_SECONDS)))

        self.budget.limits = {**limits, "rounds": self.budget.longest_s, "wait_backoff": NO_BACKOFF,
                              "wait_budget_s": NEVER, "idle_waits": NEVER, "wait_ceiling_s": ceiling}
        self.budget.long = False
        self.budget.lengthen()

    @staticmethod
    def _was_told_how(report: Report) -> bool:
        return bool(hint(report.transcript, report.lang))

    def _reminds(self) -> bool:
        if self.progress is None or not self._owes_a_reminder:
            return False

        self._owes_a_reminder, self.was_reminded = False, True
        self._early_answer = self.progress.report.answer
        self.progress.judge_objection_standing = True        # what the planner says next stands: nobody else is asked
        self.progress.history.append(NOT_YET)

        return True

    def _acted(self, *, before_the_watch: bool = False) -> None:
        if self.is_on and not before_the_watch:
            self._advice.acted()
        if self.progress is not None and self._early_answer and self.progress.report.answer == self._early_answer:
            self.progress.report.tell("")

        self._early_answer = ""
        self._is_declared = self._owes_a_reminder = self.was_reminded = False
        self._sightings.forget_screen()
