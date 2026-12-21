from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from functools import cache

import yaml

from .. import axtree
from ..actions import parse_line
from ..describe import line_description
from ..executor import FAILED, REFUSED, STALE, Result
from ..fast import BRAIN, Step
from ..lang import WORD_PATTERN, document
from ..live_results import _safe_error_message
from ..live_types import LiveReport, _ActionResult
from ..snapshot import Snapshot
from . import place, record, replay, request
from .collaborator import RoutineCommand
from .store import RoutineStore

NAME = "{name}"
PROMPT_FILE = os.path.join(axtree.ROOT, "data", "prompts", "routines.yaml")
_WORD = re.compile(WORD_PATTERN)


@dataclass(frozen=True)
class Turn:
    report: LiveReport | None = None
    steps: tuple[Step, ...] | None = None


class Routines:
    def __init__(self) -> None:
        self.finished: record.Finished | None = None

    def store(self) -> RoutineStore:
        """Read the current saved routines."""
        return RoutineStore()


def _state(command: RoutineCommand) -> Routines:
    state = getattr(command, "_routines", None)
    if state is None:
        state = Routines()
        command._routines = state
    return state


def is_enabled() -> bool:
    """Whether saving and running routines by voice is switched on (`data/fast.yaml: routines.voice`)."""
    from ..fast import config

    return bool((config().get("routines") or {}).get("voice", False))


def turn(command: RoutineCommand, text: str, lang: str, rep: LiveReport) -> Turn:
    """Handle a spoken request to save the task just finished, or to run a saved routine.

    Args:
        command: The live command the utterance belongs to.
        text: What the user said.
        lang: The language its phrases are read from.
        rep: The report of this utterance.

    Returns:
        The answered report, the planner steps for the rest of a routine that no longer matches,
        or an empty turn when the sentence is not for routines.
    """
    if not is_enabled():
        return Turn()

    save_name = request.save_request(text, lang)
    run_name = None if save_name is not None else request.run_request(text, lang)
    if save_name is None and run_name is None:
        return Turn()
    if command.addressing.ignores(text, (), False):
        return Turn(report=command._local_answer(rep, ""))

    command._drain()
    if command.halted or command.ex.stop.is_set():
        return Turn(report=command._local_answer(rep, ""))
    state = _state(command)
    if save_name is not None:
        return _save(command, state, save_name, lang, rep)

    return _run(command, state, run_name, text, lang, rep)


def remember(command: RoutineCommand, rep: LiveReport, text: str, lang: str) -> None:
    """Keep the task this command finished, so a later save has something to record."""
    actions = tuple(
        record.SessionAction(str(entry.get("line", "")), str(entry.get("status", "")),
                             entry.get("risk"), str(entry.get("kind", "")), str(entry.get("label", "")))
        for entry in rep.actions
        if entry.get("line") and entry.get("status") and entry.get("source") != "memory"
    )
    app = getattr(command, "sent_bundle_id", "") or ""
    snapshot = getattr(command, "pre_snap", None)
    routine_place = getattr(command, "site", None) or (snapshot.window if snapshot is not None else "") or app
    _state(command).finished = record.Finished(
        request=text, lang=lang, app=app,
        place=routine_place, actions=actions, elements=(),
        refused=bool(rep.refused),
    )


def message(lang: str, key: str, name: str | None = None) -> str:
    """One routines sentence of the language pack, with the routine's name put in."""
    block = document(lang).get("routines")
    text = str((block.get(key) if isinstance(block, dict) else "") or "")
    return text.replace(NAME, name) if name else text


def _save(command: RoutineCommand, state: Routines, name: str, lang: str, rep: LiveReport) -> Turn:
    if command.ex.stop.is_set() or command.halted:
        return Turn(report=command._local_answer(rep, ""))

    finished = state.finished
    if finished is None or not any(action.status == record.DONE for action in finished.actions):
        return Turn(report=command._local_answer(rep, message(lang, "nothing")))
    if not place.is_valid(finished.app, finished.place):
        return Turn(report=command._local_answer(rep, message(lang, "refused")))

    routine = record.build(name, finished)
    if routine is None:
        return Turn(report=command._local_answer(rep, message(lang, "refused")))
    if command.ex.stop.is_set() or command.halted:
        return Turn(report=command._local_answer(rep, ""))

    try:
        state.store().put(routine)
    except OSError:
        return Turn(report=command._local_answer(rep, message(lang, "store_error")))

    return Turn(report=command._local_answer(rep, message(lang, "saved", routine.name)))


def _snapshot(command: RoutineCommand) -> Snapshot | None:
    """The screen in front, or None when it cannot be read."""
    try:
        reader = command.session.reader
        return axtree.capture(reader, menus=False)
    except Exception:  # noqa: BLE001  a screen that cannot be read is never acted on
        return None


def _run(command: RoutineCommand, state: Routines, name: str, text: str, lang: str, rep: LiveReport) -> Turn:
    try:
        routine = state.store().get(name)
    except OSError as error:
        return Turn(report=command._local_answer(rep, message(lang, "store_error", str(error))))

    if routine is None:
        return Turn(report=command._local_answer(rep, message(lang, "missing", name)))

    steps = _replay_stepwise(command, routine, text, lang)

    if steps is not None and steps.handed_back and not command.halted and not command.ex.stop.is_set():
        _note_stopped_routine(command, routine, steps.completed)
        return Turn(steps=(Step(0, "task", BRAIN, None, _handback_task(text)),))

    return Turn(report=_answered(command, rep))


def _replay_stepwise(command: RoutineCommand, routine: record.Routine,
                     text: str, lang: str) -> replay.Replay | None:
    """Replay a routine one step at a time, each against a fresh snapshot."""
    request_text = _name_as_said(routine, text)
    completed_lines: list[str] = []
    binding = None
    process = None
    for index, step in enumerate(routine.steps):
        if command.ex.stop.is_set() or command.halted:
            return None

        snapshot = _snapshot(command)
        if snapshot is None or not command._same_front_app(routine.app) or not place.matches(routine, snapshot):
            return replay.Replay(tuple(completed_lines), index, True)
        if index == 0:
            binding, process = snapshot.binding, snapshot.app.get("pid")
        elif snapshot.binding != binding or snapshot.app.get("pid") != process:
            return replay.Replay(tuple(completed_lines), index, True)

        replayed = replay.replay_one(step, snapshot, request_text)

        if replayed is None or not replay.verify(step, snapshot, replayed):
            return replay.Replay(tuple(completed_lines), index, True)

        _carry_out(command, (replayed,), snapshot, lang)

        if command.ex.stop.is_set() or command.halted:
            return None

        last = _last_result(command)
        if last is None or last.status in (FAILED, REFUSED, STALE):
            return replay.Replay(tuple(completed_lines), index, True)

        completed_lines.append(replayed)

    return replay.Replay(tuple(completed_lines), len(routine.steps), False)


def _name_as_said(routine: record.Routine, text: str) -> str:
    """The routine's name as the user just said it, so a typed step keeps its accents."""
    count = len(routine.name.split())
    said = _WORD.findall(text)
    return " ".join(said[-count:]) if count and len(said) >= count else routine.name


def _last_result(command: RoutineCommand) -> _ActionResult | None:
    results = command.results
    return results[-1] if results else None


def _carry_out(command: RoutineCommand, lines: tuple[str, ...], snapshot: Snapshot, lang: str) -> None:
    """Run a routine's lines through the same executor and the same gate as any action."""
    command._hold()
    for line in lines:
        if command.ex.stop.is_set() or command.halted:
            return

        started = time.perf_counter()
        result = command.ex.run(parse_line(line), snapshot, lang)
        command.results.append(_ActionResult(line, result.status, result.detail, result.risk,
                                             started, time.perf_counter()))
        if result.risk:
            command.risky = True
        _announce(command, line, result, lang)
        if result.status == REFUSED:
            command.refused, command.halted = True, "the user said no"


def _note_stopped_routine(command: RoutineCommand, routine: record.Routine, completed: int) -> None:
    """Give the planner what was recorded as untrusted history, never as the command."""
    note = _stopped_note(routine, completed)
    if note:
        command.routine_notes = (note,)


def _stopped_note(routine: record.Routine, completed: int) -> str:
    """What the routine recorded and where it stopped, for the planner's untrusted history."""
    steps = routine.steps
    if completed >= len(steps):
        return ""
    failed = steps[completed]
    remaining = ", ".join(step.describe() for step in steps[completed + 1:]) or "none"
    return _prompt("handback_note").format(name=routine.name, failed=failed.describe(), remaining=remaining)


def _handback_task(text: str) -> str:
    """The hand-back command: only the user's own words and one fixed planner sentence."""
    return f"{text.strip()}\n{_prompt('handback_task')}"


@cache
def _prompt(key: str) -> str:
    with open(PROMPT_FILE, encoding="utf-8") as file:
        return str((yaml.safe_load(file) or {}).get(key) or "")


def _announce(command: RoutineCommand, line: str, result: Result, lang: str) -> None:
    from ..session import public_action_line
    command.notify("action", line=public_action_line(line), status=result.status,
                   description=line_description(line, lang, result.label), app=result.app or None)


def _answered(command: RoutineCommand, rep: LiveReport) -> LiveReport:
    """Count the lines a routine ran in its report, then answer with nothing left to say."""
    reference = command.t_ref or time.perf_counter()
    for line, status, detail, risk, started, ended in command.results:
        rep.actions.append({"line": line, "status": status, "detail": detail, "risk": risk,
                            "source": "fast", "t": round((started - reference) * 1e3, 1),
                            "t_done": round((ended - reference) * 1e3, 1)})
    rep.fast_actions = len(command.results)
    rep.error = _safe_error_message(command.halted)
    rep.refused = bool(command.refused)
    return command._local_answer(rep, "")
