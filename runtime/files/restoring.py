from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from ..actions import Action, parse_line
from ..host.files import Files
from . import words
from .undoing import Step
from .work import WorkRefused, work


@dataclass
class Restored:
    told: list[str] = field(default_factory=list)
    refusals: list[str] = field(default_factory=list)
    left: list[Step] = field(default_factory=list)       # what was not undone, in its order
    is_stopped: bool = False


def restore(files: Files, steps: Sequence[Step], is_stopped: Callable[[], bool]) -> Restored:
    """Take back the last work on files, the last step first.

    A step that cannot be is left with the earlier ones that touch the same files, which count on it: a folder is not
    put in the trash with a file in it that did not go back. The others are done.
    """
    restored = Restored()
    for step in steps:
        if restored.is_stopped or any(_touches(step, other) for other in restored.left):
            restored.left.append(step)
        elif left := _take_back(files, step, is_stopped, restored):
            restored.left.append(left)

    return restored


def _take_back(files: Files, step: Step, is_stopped: Callable[[], bool], restored: Restored) -> Step:
    """Do the lines of one step in turn; the ones that are left when it cannot go on."""
    for number, line in enumerate(step):
        if is_stopped():
            restored.is_stopped = True
            return step[number:]

        action = parse_line(line)
        try:
            restored.told.append(work(files, action.verb, (action.text or "", *action.arguments), is_exact=True).told)
        except WorkRefused as refused:
            restored.refusals.append(f"{line}: {refused}")
            return step[number:]

    return ()


def _touches(step: Step, other: Step) -> bool:
    """Whether two steps are about one file, or about a folder and something in it."""
    return any(path.startswith(each) or each.startswith(path) for path in _paths(step) for each in _paths(other))


def _paths(step: Step) -> list[str]:
    """Where the files of a step are before and after each line, folded and ended as folders are."""
    return [path.casefold() + os.sep for line in step for path in _ends(parse_line(line))]


def _ends(action: Action) -> tuple[str, ...]:
    path, others = action.text or "", action.arguments
    if action.verb == words.RENAME:
        return path, os.path.join(os.path.dirname(path), *others)
    if action.verb == words.MOVE:
        return path, os.path.join(*others, os.path.basename(path))

    return (path,)
