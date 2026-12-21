from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from math import log
from time import monotonic

from .actions import Action
from .snapshot import Snapshot

WAITED = "wait   -> waited {n} time(s): nothing new yet"
REPEATED = "{line}   -> the same command shortcut ran {n} times in a row on a screen that kept changing"
REPEATED_MARK = "   -> the same command shortcut ran"
LENGTHENED = "long   -> this request may go on for up to {rounds} turns"
SPENT = "the request reached its time or cost limit"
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
MOST_DOLLARS = 1.0
LONG_ROUNDS = 300
MOST_STEPS = 300
RECENT_ACTIONS = 10
MAX_REPEATS = 3
WAIT_SECONDS = 1.0
MOST_WAITS = 30
WAIT_BACKOFF = 2.0
WAIT_CEILING_SECONDS = 16.0
DEFAULT_IDLE_ROUNDS = 3


def settings() -> dict:
    from .fast import config
    return config().get("long_task") or {}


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
    longest_s: float = field(init=False)
    most_usd: float = field(init=False)
    wait_remaining_s: float = field(default=0.0, init=False)
    wait_deadline_s: float = field(default=0.0, init=False)
    private_wait_signature: int | None = field(default=None, init=False, repr=False)
    planner_turn: int = field(default=0, init=False)
    ceiling_turn: int = field(default=-1, init=False)
    last_wait_turn: int = field(default=-1, init=False)
    idle_waits: int = field(default=0, init=False)
    wait_saw_change: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        limits = self.limits
        self.longest_s = float(limits.get("longest_s", LONGEST_SECONDS))
        self.most_usd = float(limits.get("most_usd", MOST_DOLLARS))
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

    def advance(self, turn: int, has_new_effect: bool) -> None:
        """Earn one decision at the boundary after a new observed result."""
        self.planner_turn = turn
        maximum = min(int(self.limits.get("rounds", LONG_ROUNDS)), int(self.longest_s))
        if has_new_effect and turn == self.rounds + 1 and turn <= maximum:
            self.rounds = turn

    def can_recheck(self, turn: int) -> bool:
        """Allow a local delay at an adaptive boundary below the configured ceiling.

        A task waiting for the other side may poll locally until its wait ceiling.
        """
        maximum = min(int(self.limits.get("rounds", LONG_ROUNDS)), int(self.longest_s))
        if self.is_waiting_for_other_side():
            return turn <= maximum

        return turn == self.rounds + 1 and turn <= maximum and not self.waits

    def is_spent(self, seconds: float, usd: float) -> bool:
        """Check both ceilings before another round or action."""
        return not (seconds < self.longest_s and usd < self.most_usd)

    def spent_note(self, seconds: float, usd: float) -> str:
        """Name the ceiling that ended the request and its amount, for the report's note."""
        if seconds >= self.longest_s:
            return TIME_LIMIT.format(seconds=round(self.longest_s))

        return COST_LIMIT.format(dollars=round(self.most_usd, 2))

    def can_wait(self) -> bool:
        """Check the consecutive wait limit without reserving another wait.

        A long task has no consecutive wait limit; its task ceilings and the stop flag still apply.
        """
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
        self.waits += 1
        self.wait_deadline_s = 0.0
        return float(self.limits.get("wait_s", WAIT_SECONDS)) if allowed else None

    def begin_wait(self) -> float | None:
        """Start a planner's wait with task polling when turns are automatic."""
        return self._task_wait() if self.automatic and not self.long else self.wait()

    def _task_wait(self) -> float | None:
        """Count a wait that spent its ceiling with nothing new; end the task once they add up."""
        self.idle_waits = self._waits_that_spent_their_ceiling()
        if self.idle_waits >= idle_wait_limit():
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

    def private_screen(self, snapshot: Snapshot) -> int:
        """Detect private changes locally without adding their contents to planner history."""
        current = signature(snapshot)
        if self.is_waiting_for_other_side() and self.private_wait_signature not in (None, current):
            self.wait_saw_change = True
            self.wait_remaining_s = 0.0

        return current

    def remember_private_wait(self, previous: int | None, read: Callable[[object], Snapshot], acted: bool) -> None:
        """Bind a private wait to the latest local screen."""
        self.private_wait_signature = signature(read(None)) if previous is not None and acted else previous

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
    return hash((app.get("pid"), app.get("bundle_id"), snap.window, snap.dialog, parts, tuple(snap.texts)))


def skips_loop_check(verb: str, text: str | None) -> bool:
    """Whether repeating this line is how it works: scrolling, or a key that moves, not commands."""
    if verb == "scroll":
        return True

    return verb == "key" and not (text or "").lower().startswith(("cmd+", "command+", "ctrl+", "control+"))


def is_looping(ran: Sequence[tuple[str | int, int]], line: str | int, screen: int,
               action: Action | None = None, history: list[str] | None = None,
               goal: object | None = None) -> bool:
    """Whether a planner about to write this line again is going round in circles.

    It ran it three times of its last ten steps on a screen that said the same as this one, or,
    with no named goal to measure progress against, it ran the same command shortcut three times
    in a row while the screen kept changing: the planner is told once and the next repeat ends it.
    """
    if ran[-RECENT_ACTIONS:].count((line, screen)) >= MAX_REPEATS:
        return True
    if goal is not None or history is None or action is None or action.verb != "key":
        return False

    shown = action.line()
    repeats = next((count for count, (step, _) in enumerate(reversed(ran)) if step != line), len(ran))
    if repeats < MAX_REPEATS:
        return False
    if any(entry.startswith(shown + REPEATED_MARK) for entry in history):
        return True

    history.append(REPEATED.format(line=shown, n=repeats))

    return False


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
