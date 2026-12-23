from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from math import inf, log
from time import monotonic

from .snapshot import Snapshot

WAITED = "wait   -> waited {n} time(s): nothing new yet"
LENGTHENED = "long   -> this request may go on for up to {rounds} turns"
CONTINUING = "long   -> keep working while new effects are verified. Check the requested outcome before done."
TIME_LIMIT = "the request reached its time limit of {seconds} seconds"
COST_LIMIT = "the request reached its cost limit of {dollars} dollars"
STEP_LIMIT = "the request reached its action limit"
NOTHING_CAME = "nothing changed while waiting"
EARLIER = "({n} earlier actions are not shown)"
EARLIER_LINES = "({n} earlier lines are not shown)"
SUMMARY = " Executor counts for omitted lines"
HISTORY_HEAD = 6
MOST_PICTURES = 16
LONGEST_SECONDS = 1800
MOST_DOLLARS = 10.0
LONG_ROUNDS = 300
MOST_STEPS = 300
RECENT_ACTIONS = 10
MAX_REPEATS = 3
WAIT_SECONDS = 1.0
MOST_WAITS = 30
WAIT_BACKOFF = 2.0
WAIT_CEILING_SECONDS = 16.0
WAIT_BUDGET_SECONDS = 8.0
DEFAULT_IDLE_ROUNDS = 3


def settings() -> dict:
    from . import preferences
    from .fast import config
    limits = config().get("long_task") or {}
    return {**limits, "most_usd": preferences.most_usd(float(limits.get("most_usd", MOST_DOLLARS)))}


def idle_wait_limit() -> int:
    """How many waits in a row may spend their ceiling with nothing new before the task ends."""
    from .fast import config
    return int(config().get("idle_rounds") or DEFAULT_IDLE_ROUNDS)


@dataclass(frozen=True)
class AutomaticTurns:
    initial: int


@dataclass
class Budget:
    rounds: int
    pictures: int
    long: bool = False
    waits: int = 0
    limits: dict[str, float] = field(default_factory=settings, kw_only=True)
    clock: Callable[[], float] = field(default=monotonic, kw_only=True, repr=False)
    automatic: bool = field(default=False, kw_only=True)
    used_usd: float = field(default=0.0, kw_only=True)      # by an earlier part of the same request
    actions_at_progress: int = field(default=0, init=False)
    longest_s: float = field(init=False)
    most_usd: float = field(init=False)
    wait_remaining_s: float = field(default=0.0, init=False)
    wait_deadline_s: float = field(default=0.0, init=False)
    planner_turn: int = field(default=0, init=False)
    ceiling_turn: int = field(default=-1, init=False)
    last_wait_turn: int = field(default=-1, init=False)
    idle_waits: int = field(default=0, init=False)
    wait_saw_change: bool = field(default=False, init=False)
    no_change_wait_s: float = field(default=0.0, init=False)

    def __post_init__(self) -> None:
        limits = self.limits
        self.longest_s = float(limits.get("longest_s", LONGEST_SECONDS))
        self.most_usd = float(limits.get("most_usd", MOST_DOLLARS)) or inf
        self.pictures = max(self.rounds, self._picture_floor())

    def _picture_floor(self) -> int:
        """The least number of pictures a task may take, however few turns it has."""
        return min(MOST_PICTURES, max(0, self.pictures))

    def lengthen(self) -> bool:
        """Make this the budget of a long task. False when it already was."""
        if self.long:
            return False
        self.long = True
        self.rounds = max(self.rounds, min(int(self.limits.get("rounds", LONG_ROUNDS)), int(self.longest_s)))
        self.pictures = max(self.rounds, self.pictures)
        return True

    @property
    def continuing(self) -> bool:
        """Whether new effects renew this task's allowances."""
        return (self.long or self.automatic) and self.limits.get("continue_on_progress") is True

    def advance(self, turn: int, has_new_effect: bool, *, elapsed: float = 0.0, actions: int = 0) -> None:
        """Renew only on a new observed effect, never on an attempt, wait or repeated screen."""
        self.planner_turn = turn
        if self.continuing and has_new_effect and actions > self.actions_at_progress and elapsed < self.longest_s:
            self.actions_at_progress = actions
            self.longest_s = elapsed + float(self.limits.get("longest_s", LONGEST_SECONDS))
            self.rounds = max(self.rounds, turn + int(self.limits.get("rounds", LONG_ROUNDS)))
            self.pictures = max(self.pictures, self.rounds)
            return
        maximum = min(int(self.limits.get("rounds", LONG_ROUNDS)), int(self.longest_s))
        if has_new_effect and turn == self.rounds + 1 and turn <= maximum:
            self.rounds = turn

    def extension_note(self) -> str:
        """Describe the active allowance to the planner."""
        return CONTINUING if self.continuing else LENGTHENED.format(rounds=self.rounds)

    def reached_step_limit(self, actions: int, limit: int) -> bool:
        """Keep explicit action limits fixed even when the default allowance renews."""
        return actions - (self.actions_at_progress if limit == MOST_STEPS else 0) >= limit

    def can_recheck(self, turn: int) -> bool:
        """Allow a local delay at the boundary or during a wait for the other side."""
        maximum = min(int(self.limits.get("rounds", LONG_ROUNDS)), int(self.longest_s))
        if self.continuing:
            maximum = max(maximum, self.rounds + 1)
        if self.is_waiting_for_other_side():
            return turn <= maximum

        return turn == self.rounds + 1 and turn <= maximum and not self.waits

    def is_spent(self, seconds: float, usd: float) -> bool:
        """Check both ceilings before another round or action."""
        return not (seconds < self.longest_s and self.used_usd + usd < self.most_usd)

    def spent_note(self, seconds: float, usd: float) -> str:
        """Name the ceiling that ended the request and its amount, for the report's note."""
        if seconds >= self.longest_s:
            return TIME_LIMIT.format(seconds=round(self.limits.get("longest_s", LONGEST_SECONDS)))

        return COST_LIMIT.format(dollars=round(self.most_usd, 2))

    def can_wait(self) -> bool:
        """Check the consecutive wait limit without reserving another wait."""
        if self.long:
            return True

        return self.waits < int(self.limits.get("most_waits", MOST_WAITS))

    def is_waiting_for_other_side(self) -> bool:
        """Whether a task has already given the other side time to answer."""
        return (self.long or self.automatic) and self.waits > 0 and self.wait_deadline_s > 0

    def wait(self) -> float | None:
        """Count one more wait: the seconds to wait, or None when an ordinary task has waited enough."""
        if self.long:
            return self._task_wait()

        allowed = self.can_wait()
        self.waits, self.wait_deadline_s = self.waits + 1, 0.0
        return float(self.limits.get("wait_s", WAIT_SECONDS)) if allowed else None

    def begin_wait(self, *, after_action: bool = False) -> float | None:
        """Start a planner's wait: the long backoff for an open-ended task, a short bounded one otherwise,
        and right after an action, when the other side may have answered while it settled."""
        if self.no_change_waits_spent():
            return None

        return self._task_wait() if self.long and not after_action else self._short_wait()

    def _short_wait(self) -> float | None:
        """Count a short fixed wait against the consecutive limit and what a no-change screen may spend."""
        if not self.can_wait():
            return None

        self.waits += 1
        self.wait_deadline_s = 0.0
        seconds = min(float(self.limits.get("wait_s", WAIT_SECONDS)), self.no_change_budget_left())
        self.no_change_wait_s += seconds
        return seconds

    def no_change_budget_left(self) -> float:
        """The time left before a screen that does not change may no longer be waited on."""
        return max(0.0, float(self.limits.get("wait_budget_s", WAIT_BUDGET_SECONDS)) - self.no_change_wait_s)

    def no_change_waits_spent(self) -> bool:
        """Whether a task has spent the time it may give a screen that does not change."""
        return self.no_change_budget_left() <= 0.0

    def observed_change(self) -> None:
        """A wait that saw the screen change has nothing to count against the no-change budget."""
        self.no_change_wait_s = 0.0

    def reset_waits(self) -> None:
        """Forget the waits before a round that acted."""
        self.waits = 0
        self.no_change_wait_s = 0.0

    def _task_wait(self) -> float | None:
        """Count a wait that spent its ceiling with nothing new; end the task once they add up."""
        self.idle_waits = self._waits_that_spent_their_ceiling()
        if self.idle_waits >= self.limits.get("idle_waits", idle_wait_limit()):
            return None

        self.last_wait_turn = self.planner_turn
        self.wait_saw_change = False
        seconds = self._long_wait_seconds()
        self.waits += 1
        self.wait_remaining_s = max(0.0, float(self.limits.get("wait_ceiling_s", WAIT_CEILING_SECONDS)))
        self.wait_deadline_s = self.clock() + self.wait_remaining_s
        return seconds

    def _waits_that_spent_their_ceiling(self) -> int:
        """This wait and the ones before it, in a row, that spent their ceiling with nothing new."""
        spent = self.ceiling_turn == self.planner_turn and self.last_wait_turn + 1 == self.planner_turn

        return self.idle_waits + 1 if spent else 0

    def poll_wait(self, slice_seconds: float) -> float | None:
        """Reserve a short screen-poll interval until the long-wait ceiling."""
        remaining = min(self.wait_remaining_s, self.wait_deadline_s - self.clock())
        if remaining <= 0 or slice_seconds <= 0:
            self._note_ceiling(remaining)
            return None

        seconds = min(slice_seconds, remaining)
        self.wait_remaining_s -= seconds
        return seconds

    def _note_ceiling(self, remaining: float) -> None:
        """Remember that this planner turn's wait spent its ceiling without a change."""
        if remaining <= 0 and not self.wait_saw_change:
            self.ceiling_turn = self.planner_turn

    def recheck_wait(self, slice_seconds: float) -> float | None:
        """Reserve a polling slice for a long wait or an ordinary recheck delay."""
        if self.is_waiting_for_other_side():
            return self.poll_wait(slice_seconds)

        return self.wait()

    def _long_wait_seconds(self) -> float:
        """Calculate the configured backoff for a long-task wait.

        The number of waits that reach the ceiling is found first, so a backoff that grows faster
        than the ceiling does not overflow the exponent before the ceiling caps the wait.
        """
        base = float(self.limits.get("wait_s", WAIT_SECONDS))
        factor = float(self.limits.get("wait_backoff", WAIT_BACKOFF))
        ceiling = float(self.limits.get("wait_ceiling_s", WAIT_CEILING_SECONDS))
        if base <= 0 or ceiling <= base or factor <= 1:
            return min(base, ceiling)
        if self.waits >= (log(ceiling) - log(base)) / log(factor):
            return ceiling

        return min(base * factor ** self.waits, ceiling)


def is_wait(line: str) -> bool:
    """Identify the only history line a later round may replace."""
    return isinstance(line, str) and line.startswith("wait   ->")


def waited(history: list[str], n: int) -> None:
    """Say in the history that the brain waited, in one line however many times in a row."""
    if history and is_wait(history[-1]):
        history.pop()
    history.append(WAITED.format(n=n))


def signature(snap: Snapshot | None) -> int:
    """Identify a visible screen independently of element IDs or menu caching."""
    if snap is None:
        return 0

    parts = tuple(
        (e.kind, e.label, "" if e.secure else str(e.value), e.selected, e.focused, e.enabled, e.marked)
        for e in snap.elements if not e.offscreen and e.kind != "menu" and not e.seen
    )
    app = snap.app or {}
    return hash((app.get("pid"), app.get("bundle_id"), snap.window, snap.dialog, parts, tuple(snap.texts), snap.placed))


def shown(history: list[str], keep: int = 80, *, completed: Mapping[int, str] | None = None) -> list[str]:
    """Bound the history while accounting for executor receipts in the omitted range."""
    keep = max(0, keep)
    if len(history) <= keep:
        return history

    head = min(HISTORY_HEAD, max(0, keep - 1))
    end = len(history) - keep + head
    marker = EARLIER.format(n=end - head)
    if completed:
        counts = Counter(verb for position, verb in completed.items() if head <= position < end)
        if counts:
            totals = ", ".join(f"{verb}={count}" for verb, count in sorted(counts.items()))
            marker = EARLIER_LINES.format(n=end - head)
            marker += f"{SUMMARY} {head + 1}-{end} [{totals}]. Verify effects separately."

    return history[:head] + [marker] + history[end:]
