from __future__ import annotations

import math
from dataclasses import dataclass, field

from benchmark.background.limits import (ACTIVATION_SLACK_IN_SECONDS, BRING_FORWARD_MARGIN_IN_SECONDS,
                                         POINTER_TOLERANCE_IN_POINTS, USER_SWITCH_GRACE_IN_SECONDS)
from benchmark.background.schema import (Activation, AwayInterval, FocusChange, ForwardInterval, Point,
                                         PointerMove, Sample, Timeline, UserSwitch, Verdict, WindowSighting)

WINDOW_KINDS = ("focused window", "key window")


@dataclass
class _FrontWalk:
    user_pid: int
    switches: list[UserSwitch]
    user_pids: list[tuple[float, int]] = field(default_factory=list)
    changes: list[FocusChange] = field(default_factory=list)
    away: list[AwayInterval] = field(default_factory=list)
    front_pid: int = 0
    front_described: str = ""
    windows: dict[str, WindowSighting | None] = field(default_factory=dict)
    away_started_at: float | None = None
    away_pids: list[int] = field(default_factory=list)

    def user_pid_at(self, at_seconds: float) -> int:
        """The pid of the user's app at a moment, after the switches they declared."""
        return next((pid for since, pid in reversed(self.user_pids) if since <= at_seconds), self.user_pids[0][1])


def judge(timeline: Timeline) -> Verdict:
    """Turn what the witness saw into its verdict.

    Args:
        timeline: Every sample, activation and declared user switch of one watch.

    Returns:
        Every focus change and pointer move the user did not make, the time other apps held the
        front, and the intervals the target was brought forward.
    """
    readable = tuple(sample for sample in timeline.samples if sample.reading.front_app is not None)
    walk = _walk_front(readable, timeline)
    between_changes, between_away = _activations_between_samples(timeline, readable, walk)
    away = tuple(sorted(walk.away + between_away, key=lambda interval: interval.started_at_seconds))

    return Verdict(samples_taken=len(timeline.samples), unreadable_samples=len(timeline.samples) - len(readable),
                   has_activation_history=timeline.has_activation_history,
                   focus_changes=tuple(sorted(walk.changes + between_changes, key=lambda change: change.at_seconds)),
                   pointer_moves=_pointer_moves(timeline.samples), away_intervals=away,
                   forward_intervals=_forward_intervals(away, timeline))


def _walk_front(samples: tuple[Sample, ...], timeline: Timeline) -> _FrontWalk:
    user_pid = timeline.watched.user_pid
    walk = _FrontWalk(user_pid=user_pid, switches=list(timeline.switches), user_pids=[(-math.inf, user_pid)])
    if not samples:
        return walk

    walk.front_pid, walk.front_described = user_pid, f"the user's app (pid {user_pid})"
    for sample in samples:
        _note_sample(walk, sample)

    _close_away(walk, samples[-1].at_seconds, returned=False)
    return walk


def _note_sample(walk: _FrontWalk, sample: Sample) -> None:
    if sample.reading.front_app.pid != walk.front_pid:
        _note_app_change(walk, sample)
        return

    for kind in WINDOW_KINDS:
        _note_window(walk, sample, kind)


def _note_app_change(walk: _FrontWalk, sample: Sample) -> None:
    front, before = sample.reading.front_app, walk.front_described
    walk.front_pid, walk.front_described = front.pid, front.describe()
    walk.windows = {kind: _window_of(sample, kind) for kind in WINDOW_KINDS}
    if _claim_switch(walk, front.pid, sample.at_seconds):
        walk.user_pid = front.pid
        walk.user_pids.append((sample.at_seconds, front.pid))
        _close_away(walk, sample.at_seconds, returned=True)
        return

    walk.changes.append(FocusChange(sample.at_seconds, "app", before, front.describe()))
    _track_away(walk, front.pid, sample.at_seconds)


def _note_window(walk: _FrontWalk, sample: Sample, kind: str) -> None:
    seen = _window_of(sample, kind)
    if seen is None:
        return

    known = walk.windows.get(kind)
    walk.windows[kind] = seen
    if known is not None and not seen.is_same_window(known):
        walk.changes.append(FocusChange(sample.at_seconds, kind, known.describe(), seen.describe()))


def _window_of(sample: Sample, kind: str) -> WindowSighting | None:
    reading = sample.reading
    return reading.focused_window if kind == "focused window" else reading.key_window


def _claim_switch(walk: _FrontWalk, pid: int, at_seconds: float) -> bool:
    for switch in walk.switches:
        if _is_declared(switch, pid, at_seconds):
            walk.switches.remove(switch)
            return True
    return False


def _is_declared(switch: UserSwitch, pid: int, at_seconds: float) -> bool:
    return switch.to_pid == pid and switch.at_seconds <= at_seconds <= switch.at_seconds + USER_SWITCH_GRACE_IN_SECONDS


def _track_away(walk: _FrontWalk, front_pid: int, at_seconds: float) -> None:
    if front_pid == walk.user_pid:
        _close_away(walk, at_seconds, returned=True)
        return

    if walk.away_started_at is None:
        walk.away_started_at, walk.away_pids = at_seconds, []
    if front_pid not in walk.away_pids:
        walk.away_pids.append(front_pid)


def _close_away(walk: _FrontWalk, at_seconds: float, returned: bool) -> None:
    if walk.away_started_at is None:
        return

    walk.away.append(AwayInterval(walk.away_started_at, at_seconds, tuple(walk.away_pids), returned))
    walk.away_started_at, walk.away_pids = None, []


def _activations_between_samples(timeline: Timeline, samples: tuple[Sample, ...],
                                 walk: _FrontWalk) -> tuple[list[FocusChange], list[AwayInterval]]:
    changes: list[FocusChange] = []
    away: list[AwayInterval] = []
    for activation in sorted(timeline.activations, key=lambda each: each.at_seconds):
        user_pid = walk.user_pid_at(activation.at_seconds)
        if activation.app.pid == user_pid or _is_excused(timeline, activation) or _is_seen(samples, activation):
            continue

        changes.append(FocusChange(activation.at_seconds, "activation between samples", f"pid {user_pid}",
                                   activation.app.describe()))
        away.append(_interval_after(activation, timeline, samples, user_pid))

    return changes, away


def _is_excused(timeline: Timeline, activation: Activation) -> bool:
    return any(_is_declared(switch, activation.app.pid, activation.at_seconds) for switch in timeline.switches)


def _is_seen(samples: tuple[Sample, ...], activation: Activation) -> bool:
    return any(abs(sample.at_seconds - activation.at_seconds) <= ACTIVATION_SLACK_IN_SECONDS
               and sample.reading.front_app.pid == activation.app.pid for sample in samples)


def _interval_after(activation: Activation, timeline: Timeline, samples: tuple[Sample, ...],
                    user_pid: int) -> AwayInterval:
    at_seconds = activation.at_seconds
    next_sample = next((sample for sample in samples if sample.at_seconds > at_seconds), None)
    returns = (each for each in timeline.activations if each.at_seconds > at_seconds and each.app.pid == user_pid)
    back = next(returns, None)
    if back is not None and (next_sample is None or back.at_seconds <= next_sample.at_seconds):
        return AwayInterval(at_seconds, back.at_seconds, (activation.app.pid,), returned=True)

    if next_sample is None:
        return AwayInterval(at_seconds, at_seconds, (activation.app.pid,), returned=False)

    returned = next_sample.reading.front_app.pid == user_pid
    return AwayInterval(at_seconds, next_sample.at_seconds, (activation.app.pid,), returned)


def _pointer_moves(samples: tuple[Sample, ...]) -> tuple[PointerMove, ...]:
    moves: list[PointerMove] = []
    anchor: Point | None = None
    for sample in samples:
        pointer = sample.reading.pointer
        if pointer is None:
            continue

        if anchor is None:
            anchor = pointer
            continue

        if math.dist(anchor, pointer) > POINTER_TOLERANCE_IN_POINTS:
            moves.append(PointerMove(sample.at_seconds, anchor, pointer))
            anchor = pointer

    return tuple(moves)


def _forward_intervals(away: tuple[AwayInterval, ...], timeline: Timeline) -> tuple[ForwardInterval, ...]:
    target_pid = timeline.watched.target_pid
    return tuple(ForwardInterval(interval, _is_pointer_back(timeline.samples, interval))
                 for interval in away if set(interval.pids) == {target_pid})


def _is_pointer_back(samples: tuple[Sample, ...], interval: AwayInterval) -> bool:
    pointers = [(sample.at_seconds, sample.reading.pointer) for sample in samples if sample.reading.pointer is not None]
    before = [pointer for at_seconds, pointer in pointers if at_seconds < interval.started_at_seconds]
    if not before:
        return True

    settled = interval.ended_at_seconds + BRING_FORWARD_MARGIN_IN_SECONDS
    after = next((pointer for at_seconds, pointer in pointers if at_seconds >= settled), pointers[-1][1])
    return math.dist(before[-1], after) <= POINTER_TOLERANCE_IN_POINTS
