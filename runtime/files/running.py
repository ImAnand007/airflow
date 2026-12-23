from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from .. import host
from ..actions import Action, parse
from ..effects import Effect
from ..pagenote import page_note
from ..result import DONE, DRY, FAILED, NOOP, REFUSED, STOPPED, Result
from ..safety import Risk, classify
from . import words
from .listing import listing
from .undoing import FileUndo, is_undo
from .work import Done, WorkRefused, work

if TYPE_CHECKING:
    from ..host.files import Files


class Worker(Protocol):
    dry_run: bool
    vault: object
    file_undo: FileUndo

    def _is_stopped(self) -> bool: ...

    def _ask(self, risk: Risk, lang_code: str) -> bool: ...


def run(worker: Worker, action: Action, lang_code: str) -> Result | None:
    """Carry out a line that works on files by path, or the undo of the last ones; None for any other line.

    No window is read, moved or waited for.

    Args:
        worker: The executor, for the stop, the execution policy and what it did last.
        action: The line.
        lang_code: The language a question is asked in.
    """
    if action.verb in words.VERBS:
        return _run(worker, action, lang_code)
    if is_undo(action.verb, action.text or "") and not worker.dry_run and (lines := worker.file_undo.take()):
        return _undone(worker, action.line(), lines)

    worker.file_undo.saw(action.verb)

    return None


def _run(worker: Worker, action: Action, lang_code: str) -> Result:
    line, risk = action.line(), classify(action, None)
    kind = risk.kind if risk is not None else None
    if worker.dry_run:
        return Result(DRY, line, risk=kind)
    if risk is not None and not worker._ask(risk, lang_code):
        return Result(STOPPED if worker._is_stopped() else REFUSED, line, "not confirmed", risk=kind)
    if worker._is_stopped():
        return Result(STOPPED, line)

    files = host.current().files
    try:
        if action.verb == words.LIST:
            return _listed(files, action)

        done = _work(files, action)
    except WorkRefused as refused:
        return Result(FAILED, line, str(refused), risk=kind)

    if not done.undo:
        return Result(DONE if done.has_changed else NOOP, line, done.told, risk=kind)

    worker.file_undo.did(done.undo, worker.vault)

    return Result(DONE, line, done.told + words.UNDO.format(lines=", then ".join(done.undo)), risk=kind,
                  effect=Effect.VERIFIED)


def _work(files: Files, action: Action) -> Done:
    return work(files, action.verb, (action.text or "", *action.arguments))


def _listed(files: Files, action: Action) -> Result:
    title, rows = listing(files, action.text or "")

    return Result(DONE, action.line(), title, note=(page_note(title, rows), [title, rows]))


def _undone(worker: Worker, line: str, lines: list[str]) -> Result:
    """Take back the last work on files, the last line first, and stop at the first that cannot be."""
    files, told = host.current().files, []
    for action in parse("\n".join(lines)):
        if worker._is_stopped():
            return Result(STOPPED, line, "; ".join(told))
        try:
            told.append(_work(files, action).told)
        except WorkRefused as refused:
            return Result(FAILED, line, "; ".join((*told, f"{action.line()}: {refused}")))

    return Result(DONE, line, "; ".join((words.UNDONE, *told)), effect=Effect.VERIFIED)
