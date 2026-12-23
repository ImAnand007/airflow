from __future__ import annotations

from typing import TYPE_CHECKING

from . import historyprivacy
from .files.words import VERBS as FILE_VERBS

if TYPE_CHECKING:
    from .actions import Action
    from .result import Result
    from .snapshot import Element

DETAIL_CHARS = 80            # how much of an action's detail the planner history keeps (a copy's first words)
FILE_DETAIL_CHARS = 600      # what a file is called now and the lines that undo it, both whole


def entry(action: Action, result: Result, touched: Element | None, *, is_cloud: bool, sees_content: bool) -> str:
    """The line of the history for one that ran, with the control it was done on and what came of it.

    Args:
        action: The line that ran.
        result: What the executor says of it.
        touched: The control it named.
        is_cloud: Whether the planner is in the cloud.
        sees_content: Whether it is shown more than the names of controls: what a file is called is content.
    """
    if action.verb == "copy" and not is_cloud:
        return f"{result.action}   -> {result.status}"

    line = historyprivacy.named(result.action, touched if is_cloud and sees_content else None)
    if not result.detail or (is_cloud and not sees_content):
        return line

    return f"{line}   -> {result.detail[:FILE_DETAIL_CHARS if action.verb in FILE_VERBS else DETAIL_CHARS]}"
