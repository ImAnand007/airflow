from __future__ import annotations

from collections.abc import Sequence
from itertools import takewhile

from . import clicktrail
from .actions import VERBS
from .actiontiming import extract_verb
from .judging.completion import ACT_FIRST, NOT_DONE
from .moving import telling
from .progress.cycles import CYCLE, UNDONE_CLICKS
from .progress.messages import ANSWER_SIGHT_HINT, NO_EFFECT, REJECTED, UNKNOWN
from .progress.roundtrip import GOING_ROUND
from .snapshot import Snapshot
from .switching import ALREADY_SEEN
from .taskends import KEEP_ACTING, STALE_REPLAN

SETBACKS = tuple(hint.partition("{")[0] for hint in (
    NO_EFFECT, REJECTED, UNKNOWN, ANSWER_SIGHT_HINT, ACT_FIRST, NOT_DONE, CYCLE, ALREADY_SEEN, KEEP_ACTING, STALE_REPLAN))
GOING_NOWHERE = tuple(note.partition("{")[0] for note in (UNDONE_CLICKS, GOING_ROUND))
LOOK = "look"
WRITING_VERBS = frozenset({"key", "paste", "type"})
ACTING_VERBS = frozenset(VERBS) - {"look", "wait", "read", "note"}     # the rest leave the last step as it was


def is_called_for(history: Sequence[str], notes: Sequence[str] | None, screen: Snapshot | None,
                  is_chosen: bool = False) -> bool:
    """Whether a turn has something to work out.

    Its last step came to nothing, its clicks undo each other, it goes in circles, it is told what clicks uncovered, it
    looks at what it just wrote, which with no thought it writes again, or an open menu asks for one of its choices, which may write
    what was asked in another way. What moves by itself goes on during the thought, so there only a step that came to
    nothing asks for it: no timed line does, and what the others do can wait.

    Args:
        history: What the planner is told of what ran.
        notes: The notes of the turn, the picture's own last.
        screen: The read the turn is planned on.
        is_chosen: Whether the activity, a recovery or the person's own setting already asks for thought.
    """
    if telling.is_told(notes):
        return _came_to_nothing(history)
    if is_chosen:
        return True
    if screen is not None and screen.context_menu or any(note.startswith(GOING_NOWHERE) for note in notes or ()):
        return True
    if _looks_at_what_it_wrote(history):
        return True

    return clicktrail.is_told(notes) or _came_to_nothing(history)


def _came_to_nothing(history: Sequence[str]) -> bool:
    said_since = takewhile(lambda line: extract_verb(line) not in ACTING_VERBS, reversed(history))

    return any(line.startswith(SETBACKS) for line in said_since)


def _looks_at_what_it_wrote(history: Sequence[str]) -> bool:
    """Whether the last step was to look, and the one before looking wrote something or pressed a key."""
    verbs = [verb for line in history if (verb := extract_verb(line)) in VERBS]
    looks = len(list(takewhile(lambda verb: verb == LOOK, reversed(verbs))))

    return 0 < looks < len(verbs) and verbs[-looks - 1] in WRITING_VERBS
