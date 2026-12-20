from __future__ import annotations

import time
from dataclasses import dataclass, replace

from .. import axtree
from ..actions import parse_line
from ..describe import line_description
from ..executor import REFUSED, Result
from ..fast import BRAIN, Step
from ..lang import document
from ..live_results import _safe_error_message
from ..live_types import LiveReport, _ActionResult
from ..snapshot import Element, Snapshot
from . import record, replay, request
from .store import RoutineStore

NAME = "{name}"


@dataclass(frozen=True)
class Turn:
    report: LiveReport | None = None
    steps: tuple[Step, ...] | None = None


class Routines:
    def __init__(self) -> None:
        self._store: RoutineStore | None = None
        self.finished: record.Finished | None = None

    def store(self) -> RoutineStore:
        """The saved routines, read once for this command."""
        if self._store is None:
            self._store = RoutineStore()
        return self._store


def _state(command: object) -> Routines:
    state = getattr(command, "_routines", None)
    if state is None:
        state = Routines()
        command._routines = state
    return state


def turn(command: object, text: str, lang: str, rep: LiveReport) -> Turn:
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
    state = _state(command)

    save_name = request.save_request(text, lang)
    if save_name is not None:
        return _save(command, state, save_name, lang, rep)

    run_name = request.run_request(text, lang)
    if run_name is not None:
        return _run(command, state, run_name, text, lang, rep)

    return Turn()


def remember(command: object, rep: LiveReport, text: str, lang: str) -> None:
    """Keep the task this command finished, so a later save has something to record."""
    actions = tuple(record.SessionAction(entry["line"], entry["status"]) for entry in rep.actions
                    if entry.get("line") and entry.get("status") and entry.get("source") != "memory")
    app = getattr(command, "sent_bundle_id", None) or ""
    _state(command).finished = record.Finished(request=text, lang=lang, app=app,
                                               place=getattr(command, "site", None) or app,
                                               actions=actions, elements=(), refused=bool(rep.refused))


def message(lang: str, key: str, name: str | None = None) -> str:
    """One routines sentence of the language pack, with the routine's name put in."""
    block = document(lang).get("routines")
    text = str((block.get(key) if isinstance(block, dict) else "") or "")
    return text.replace(NAME, name) if name else text


def _save(command: object, state: Routines, name: str, lang: str, rep: LiveReport) -> Turn:
    finished = state.finished
    if finished is None or not any(action.status == record.DONE for action in finished.actions):
        return Turn(report=command._local_answer(rep, message(lang, "nothing")))

    routine = record.build(name, replace(finished, elements=_elements(command)))
    if routine is None:
        return Turn(report=command._local_answer(rep, message(lang, "refused")))

    state.store().put(routine)
    return Turn(report=command._local_answer(rep, message(lang, "saved", routine.name)))


def _elements(command: object) -> tuple[Element, ...]:
    snapshot = _snapshot(command)
    return () if snapshot is None else tuple(snapshot.elements)


def _snapshot(command: object) -> Snapshot | None:
    """The screen in front, or None when it cannot be read."""
    try:
        return axtree.capture(command.session.reader, menus=False)
    except Exception:  # noqa: BLE001  a screen that cannot be read is never acted on
        return None


def _run(command: object, state: Routines, name: str, text: str, lang: str, rep: LiveReport) -> Turn:
    routine = state.store().get(name)
    if routine is None:
        return Turn(report=command._local_answer(rep, message(lang, "missing", name)))

    if not command._same_front_app(routine.app):
        return Turn()

    snapshot = _snapshot(command)
    if snapshot is None:
        return Turn()

    replayed = replay.replay(routine, snapshot)
    _carry_out(command, replayed.lines, snapshot, lang)

    if replayed.handed_back and not command.halted and not command.ex.stop.is_set():
        return Turn(steps=(Step(0, "task", BRAIN, None, text),))

    return Turn(report=_answered(command, rep))


def _carry_out(command: object, lines: tuple[str, ...], snapshot: Snapshot, lang: str) -> None:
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


def _announce(command: object, line: str, result: Result, lang: str) -> None:
    from ..session import public_action_line
    command.notify("action", line=public_action_line(line), status=result.status,
                   description=line_description(line, lang, result.label), app=result.app or None)


def _answered(command: object, rep: LiveReport) -> LiveReport:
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
