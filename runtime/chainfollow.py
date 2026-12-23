from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from typing import Protocol

from . import livefield, redrawn, settling
from .actions import Action, DIRECTIONS
from .axtree import Snapshot
from .chain import STALE_CHAIN, TEXT_VERBS, can_chain_points, follows, misses_a_new_field
from .consent import SELECTABLE_KINDS
from .executor import STALE
from .look import Picture, PictureRequest
from .pointfresh import PointLine, follow_own_step, revive_point_line
from .progress.goals import Outcome
from .progress.screen import Screen
from .progress.stagnation import calm
from .progress.tracker import Progress
from .result import Result
from .replanwait import is_same_app_change
from .revealed import find_revealed
from .revision import STALE_READ, Reply, followed, is_same_one
from .safety import StopFlag
from .screencache import QUIET
from .session_types import Report
from .taskends import drop_chain, tell_left_over
from .world.submenu import is_within_reach

STALE_LINE = (STALE, STALE_READ)
LONGEST_MENU_FADE_IN_SECONDS = 0.6
CYCLE_LINE = ("skipped", "the lines before it were repeating without an effect")


class ChainReader(Protocol):
    def pump(self, seconds: float) -> None: ...


class ChainExecutor(Protocol):
    dry_run: bool
    stop: StopFlag


class ChainHost(Protocol):
    reader: ChainReader
    ex: ChainExecutor
    chain_settle_s: float
    generation: int
    monotonic: Callable[[], float]

    def _settled(self, snap: Snapshot, heard: object, read_back: bool = False) -> Snapshot: ...

    def _once_it_answers(self, snap: Snapshot, pressed: object, next_one: object = None) -> Snapshot: ...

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
    is_browser: bool = False


@dataclass(frozen=True)
class ChainStep:
    action: Action | None = None
    snapshot: Snapshot | None = None
    replan: bool | None = None
    spent: float = 0.0


def follow_chain(host: ChainHost, state: ChainState) -> ChainStep:
    """Continue a reply after a tree-changing action on a fresh read when it still follows."""
    host.generation += 1
    next_action = next(state.plan, None)
    if next_action is not None and next_action.verb == "done":
        return _done_step(host, state)

    is_over = state.ran >= state.chain_limit
    if next_action is None or host.ex.dry_run or (is_over and tell_left_over(state.history, next_action)):
        return ChainStep(replan=True)

    opens_menu = state.action.verb == "menu"
    if opens_menu and next_action.kind != "menuitem":
        return ChainStep(replan=True)

    if state.cloud and _is_directional_scroll(state.action) and _is_directional_scroll(next_action):
        return ChainStep(replan=True)

    fresh, spent = _read_after_action(host, state, next_action)
    if opens_menu and not is_within_reach(next_action, fresh):
        return ChainStep(replan=True, spent=spent)

    next_action, keeps = _kept_action(state, fresh, next_action)
    if keeps:
        return _continued(host, state, fresh, next_action, spent)

    return _dropped(state, next_action, spent)


def _is_directional_scroll(action: Action) -> bool:
    return action.verb == "scroll" and action.text in DIRECTIONS


def _done_step(host: ChainHost, state: ChainState) -> ChainStep:
    if state.progress:
        replan = host._verify_completion(state.progress, state.snapshot, state.pressed, state.pictures)

        return ChainStep(replan=replan)

    state.report.finished = True

    return ChainStep()


def _read_after_action(host: ChainHost, state: ChainState, next_action: Action) -> tuple[Snapshot, float]:
    if host.ex.stop.is_set():
        host.generation += 1
        return state.snapshot, 0.0

    if next_action.target is None and next_action.target2 is None:
        heard = state.heard if _safe_for_watch(state) else None
        fresh = host._settled(state.snapshot, heard, _verified_interval(state))
        spent = 0.0
    else:
        started = host.monotonic()
        fresh = _past_a_closing_menu(host, state, _targeted_fresh(host, state, next_action))
        spent = max(0.0, host.monotonic() - started)
    host.generation += 1

    return fresh, spent


def _targeted_fresh(host: ChainHost, state: ChainState, next_action: Action) -> Snapshot:
    if not _verified_interval(state):
        _give_time_to_show(host, state)
    if host.ex.stop.is_set():
        return state.snapshot
    planned = state.reply.planned(next_action)
    named = planned.get(next_action.target) if planned is not None else None

    return host._once_it_answers(host._read_front(None), state.pressed, named.handle if named is not None else None)


def _give_time_to_show(host: ChainHost, state: ChainState) -> None:
    maximum_s = max(0.0, host.chain_settle_s)
    deadline = host.monotonic() + maximum_s
    quiet = _awaits_typed_text(host, state, deadline) or _awaits_targeted_change(host, state, maximum_s)
    remaining = max(0.0, deadline - host.monotonic())
    if remaining > 0 and not host.ex.stop.is_set() and (not quiet or state.action.verb == "press"):
        host.reader.pump(remaining)


def _past_a_closing_menu(host: ChainHost, state: ChainState, fresh: Snapshot) -> Snapshot:
    """The read once the menu an item was chosen from is gone: while it fades it still hides the window's controls."""
    deadline = host.monotonic() + LONGEST_MENU_FADE_IN_SECONDS
    is_chosen = state.snapshot.context_menu and state.action.verb == "press"
    while is_chosen and fresh.context_menu and host.monotonic() < deadline and not host.ex.stop.is_set():
        host.reader.pump(livefield.POLL_IN_SECONDS)
        fresh = host._read_front(None)

    return fresh


def _awaits_typed_text(host: ChainHost, state: ChainState, deadline: float) -> bool:
    """Wait for a field to show the text typed into it, which is all that such a step does to it."""
    field, accessibility = state.snapshot.get(state.action.target), getattr(host.reader, "ax", None)
    if state.action.verb != "type" or field is None or field.secure or state.result.fallback or state.result.risk:
        return False

    while not livefield.shows_typed(accessibility, state.action, field):
        if host.ex.stop.is_set() or host.monotonic() >= deadline:
            return False
        host.reader.pump(livefield.POLL_IN_SECONDS)

    return True


def _awaits_targeted_change(host: ChainHost, state: ChainState, maximum_s: float) -> bool:
    heard = state.heard
    if maximum_s <= 0 or not _safe_for_watch(state) or not _is_heard(heard):
        return False
    waits = settling.waits_for({}, maximum_s)
    said, _ = settling.wait_for_quiet(heard, waits, host.reader.pump, host.ex.stop.is_set, host.monotonic)

    return said == QUIET


def _is_heard(heard: object) -> bool:
    return (isinstance(heard, tuple) and len(heard) == 2
            and callable(getattr(heard[0], "settle", None)))


def _safe_for_watch(state: ChainState) -> bool:
    if state.result.fallback or state.result.risk:
        return False

    return is_same_app_change(state.action, state.snapshot, is_browser=state.is_browser)


def _verified_interval(state: ChainState) -> bool:
    return settling.verified_success(state.result) and _safe_for_watch(state)


def _kept_action(state: ChainState, fresh: Snapshot, next_action: Action) -> tuple[Action, bool]:
    if next_action.is_trap or next_action.target is None and next_action.target2 is None:
        keeps = follows(state.snapshot, fresh, state.action, next_action,
                        opened=state.result.target_app, new_tab=state.result.new_tab)

        return next_action, keeps

    if next_action.start is not None and state.picture is not None:
        line = PointLine(next_action, state.reply.snapshot, fresh, state.picture, state.pictures, state.reply.earlier)
        revived = revive_point_line(line) or follow_own_step(line, state.action) or find_revealed(line)
        if revived is None:
            return next_action, False

        state.report.stale_kept += 1

        return revived, True

    if misses_a_new_field(state.snapshot, fresh, state.action, next_action):
        return next_action, False
    kept = (followed(state.reply.planned(next_action), fresh, next_action)
            or followed(_with_pressed_selected(state, next_action), fresh, next_action))

    return kept or next_action, kept is not None or can_chain_points(state.snapshot, fresh, next_action)


def _with_pressed_selected(state: ChainState, next_action: Action) -> Snapshot | None:
    """The planned screen as the last press leaves it, when it pressed one other row or cell of a list."""
    planned, pressed = redrawn.carried(state.reply.snapshot, state.snapshot), state.snapshot.get(state.action.target)
    if planned is None or pressed is None or state.action.verb != "press" or state.action.start is not None:
        return None
    if pressed.kind not in SELECTABLE_KINDS or next_action.target == pressed.id and next_action.verb not in TEXT_VERBS:
        return None

    return replace(planned, elements=[
        replace(element, selected=is_same_one(pressed, element)) if element.kind in SELECTABLE_KINDS else element
        for element in planned.elements])


def _continued(host: ChainHost, state: ChainState, fresh: Snapshot, next_action: Action,
               spent: float) -> ChainStep:
    goal = state.progress.goal if state.progress else None
    waits_for_picture = bool(goal and goal.readings and goal.inspect(fresh) == Outcome.UNKNOWN)
    if state.progress is None or waits_for_picture or _shows_only_in_a_picture(state.progress, fresh):
        return ChainStep(action=next_action, snapshot=fresh, spent=spent)
    if not state.progress.observe(fresh):
        return ChainStep(snapshot=fresh, spent=spent)
    if 0 < state.progress.cycle_steps <= state.ran:
        state.report.not_run(next_action.line(), CYCLE_LINE, 0.0, "cycle")
        return ChainStep(snapshot=fresh, replan=True, spent=spent)

    return ChainStep(action=next_action, snapshot=fresh, spent=spent)


def _shows_only_in_a_picture(progress: Progress, fresh: Snapshot) -> bool:
    """Whether a step on a pictured screen left the read as it was: the next picture says what it did."""
    pictured = progress.current
    if progress.goal is not None or progress.has_pending_edits or pictured is None or not pictured.pixels:
        return False

    return not pictured.change(Screen.read(calm(fresh), None), progress.gesture)


def _dropped(state: ChainState, next_action: Action, spent: float) -> ChainStep:
    elapsed = round((time.perf_counter() - state.started) * 1e3, 1)
    if next_action.target is None and next_action.target2 is None:
        state.report.not_run(next_action.line(), (STALE, STALE_CHAIN), elapsed, "chain")
        stopped, replan = drop_chain(state.history, next_action, state.cloud)
        state.report.stopped = stopped

        return ChainStep(replan=replan, spent=spent)

    state.report.stale_dropped += 1
    state.report.not_run(next_action.line(), STALE_LINE, elapsed, "chain_target")
    state.history.append(f"{next_action.line()}   -> {STALE}: {STALE_READ}")

    return ChainStep(replan=not state.progress or state.progress.missed(next_action), spent=spent)
