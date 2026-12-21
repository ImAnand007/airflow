from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

from . import settling
from .actions import Action
from .axtree import Snapshot
from .chain import STALE_CHAIN, can_chain_points, follows
from .executor import STALE
from .look import Picture, PictureRequest
from .pointfresh import PointLine, revive_point_line
from .progress.goals import Outcome
from .progress.tracker import Progress
from .result import Result
from .revision import STALE_READ, Reply, is_same_element
from .session_types import Report
from .taskends import drop_chain

STALE_LINE = (STALE, STALE_READ)


class ChainReader(Protocol):
    def pump(self, seconds: float) -> None: ...


class ChainExecutor(Protocol):
    dry_run: bool


class ChainHost(Protocol):
    reader: ChainReader
    ex: ChainExecutor
    chain_settle_s: float
    generation: int

    def _settled(self, snap: Snapshot, heard: object, read_back: bool = False) -> Snapshot: ...

    def _once_it_answers(self, snap: Snapshot, pressed: object) -> Snapshot: ...

    def _read_front(self, heard: object) -> Snapshot: ...

    def _verify_completion(self, progress: Progress, snapshot: Snapshot, pressed: object,
                           pictures: PictureRequest | None) -> bool: ...


@dataclass(frozen=True)
class ChainState:
    action: Action
    plan: Iterator[Action]
    progress: Progress | None
    picture: Picture | None
    pictures: PictureRequest | None
    snapshot: Snapshot
    reply: Reply
    heard: object
    pressed: object
    ran: int
    chain_limit: int
    result: Result
    report: Report
    history: list[str]
    cloud: bool
    started: float


@dataclass(frozen=True)
class ChainStep:
    action: Action | None = None
    snapshot: Snapshot | None = None
    replan: bool | None = None


def follow_chain(host: ChainHost, state: ChainState) -> ChainStep:
    """Continue a reply after a tree-changing action on a fresh read when it still follows."""
    host.generation += 1
    next_action = next(state.plan, None)
    if next_action is not None and next_action.verb == "done":
        return _done_step(host, state)

    if next_action is None or state.action.verb == "menu" or state.ran >= state.chain_limit or host.ex.dry_run:
        return ChainStep(replan=True)

    fresh = _read_after_action(host, state, next_action)
    next_action, keeps = _kept_action(state, fresh, next_action)
    if keeps:
        return _continued(host, state, fresh, next_action)

    return _dropped(state, next_action)


def _done_step(host: ChainHost, state: ChainState) -> ChainStep:
    if state.progress:
        replan = host._verify_completion(state.progress, state.snapshot, state.pressed, state.pictures)

        return ChainStep(replan=replan)

    state.report.finished = True

    return ChainStep()


def _read_after_action(host: ChainHost, state: ChainState, next_action: Action) -> Snapshot:
    if next_action.target is None and next_action.target2 is None:
        fresh = host._settled(state.snapshot, state.heard, settling.effect_was_read_back(state.result.detail))
    else:
        host.reader.pump(host.chain_settle_s)
        fresh = host._once_it_answers(host._read_front(None), state.pressed)
    host.generation += 1

    return fresh


def _kept_action(state: ChainState, fresh: Snapshot, next_action: Action) -> tuple[Action, bool]:
    if next_action.target is None and next_action.target2 is None:
        keeps = follows(state.snapshot, fresh, state.action, next_action,
                        opened=state.result.target_app, new_tab=state.result.new_tab)

        return next_action, keeps

    if next_action.start is not None and state.picture is not None:
        revived = revive_point_line(PointLine(next_action, state.reply.snapshot, fresh,
                                              state.picture, state.pictures))
        if revived is None:
            return next_action, False

        state.report.stale_kept += 1

        return revived, True

    keeps = is_same_element(state.reply.snapshot, fresh, next_action) or can_chain_points(
        state.snapshot, fresh, next_action)

    return next_action, keeps


def _continued(host: ChainHost, state: ChainState, fresh: Snapshot, next_action: Action) -> ChainStep:
    goal = state.progress.goal if state.progress else None
    waits_for_picture = bool(goal and goal.readings and goal.inspect(fresh) == Outcome.UNKNOWN)
    if state.progress and not waits_for_picture and not state.progress.observe(fresh):
        return ChainStep(snapshot=fresh)

    return ChainStep(action=next_action, snapshot=fresh)


def _dropped(state: ChainState, next_action: Action) -> ChainStep:
    elapsed = round((time.perf_counter() - state.started) * 1e3, 1)
    if next_action.target is None and next_action.target2 is None:
        state.report.not_run(next_action.line(), (STALE, STALE_CHAIN), elapsed)
        stopped, replan = drop_chain(state.history, next_action, state.cloud)
        state.report.stopped = stopped

        return ChainStep(replan=replan)

    state.report.stale_dropped += 1
    state.report.not_run(next_action.line(), STALE_LINE, elapsed)
    state.history.append(f"{next_action.line()}   -> {STALE}: {STALE_READ}")

    return ChainStep(replan=not state.progress or state.progress.missed(next_action))
