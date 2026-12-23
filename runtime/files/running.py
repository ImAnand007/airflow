from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from .. import host
from ..effects import Effect
from ..pagenote import page_note
from ..result import DONE, DRY, FAILED, NOOP, REFUSED, STOPPED, Result
from ..safety import Risk, classify
from . import words
from .listing import listing
from .work import WorkRefused, work

if TYPE_CHECKING:
    from ..actions import Action
    from ..host.files import Files


def run(action: Action, *, is_dry_run: bool, is_stopped: Callable[[], bool],
        may_go_on: Callable[[Risk], bool]) -> Result:
    """Carry out a line that works on files by path: no window is read, moved or waited for.

    Args:
        action: The line.
        is_dry_run: Whether nothing is to be changed.
        is_stopped: Whether the person stopped the agent.
        may_go_on: What the execution policy says of a line with a risk.
    """
    line, risk = action.line(), classify(action, None)
    kind = risk.kind if risk is not None else None
    if is_dry_run:
        return Result(DRY, line, risk=kind)
    if risk is not None and not may_go_on(risk):
        return Result(STOPPED if is_stopped() else REFUSED, line, "not confirmed", risk=kind)
    if is_stopped():
        return Result(STOPPED, line)

    try:
        return _done(action, line, kind, host.current().files)
    except WorkRefused as refused:
        return Result(FAILED, line, str(refused), risk=kind)


def _done(action: Action, line: str, kind: str | None, files: Files) -> Result:
    if action.verb == words.LIST:
        title, rows = listing(files, action.text or "")

        return Result(DONE, line, title, note=(page_note(title, rows), [title, rows]))

    done = work(files, action.verb, (action.text or "", *action.arguments))
    if not done.has_changed:
        return Result(NOOP, line, done.told)

    return Result(DONE, line, done.told, risk=kind, effect=Effect.VERIFIED)
