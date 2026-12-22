from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from ..actions import Action
from ..progress.edits import ARROWS
from ..rows import ROW_KINDS
from .controls import CONTENT_KINDS
from .parameters import FIELD_KINDS
from .said import is_said
from .schema import Performed

ONE_LINE_FIELDS = FIELD_KINDS - {"textarea"}                   # typing in one replaces what it held
PLACE_KINDS = CONTENT_KINDS | FIELD_KINDS | {"tab"}            # going to one again repeats no work
KEYS_THAT_MOVE = ARROWS | {"tab", "shift+tab", "home", "end", "pageup", "pagedown"}
PASSING_VERBS = frozenset(("press", "open", "focus", "menu", "scroll", "key", "type"))


def straightened(steps: Sequence[Performed]) -> tuple[Performed, ...]:
    """The steps without those that changed nothing and the ways round that led back to a screen already seen."""
    kept: list[Performed] = []
    for place, step in enumerate(steps):
        is_last = place == len(steps) - 1
        if step.is_aside:
            continue
        if step.action.verb == "scroll" and not step.appeared and not is_last:
            continue

        start = next((index for index, earlier in enumerate(kept) if not is_last and _is_back_at(earlier, step)
                      and _leaves_nothing(kept[index + 1:], steps[place + 1:])), None)
        if start is not None:
            del kept[start:]
        elif kept and _is_replaced(kept[-1], step):
            kept.pop()
        kept.append(step)

    return tuple(kept)


def repeated(steps: Sequence[Performed]) -> set[Performed]:
    """The steps a task took more than once: a loop, a way round or work that was started over."""
    times = Counter(map(_done, steps))

    return {step for step in steps if times[_done(step)] > 1}


def commits_twice(steps: Sequence[Performed]) -> bool:
    """Whether a control or a key that may commit something was used again after other steps: they may do two things."""
    return any(_is_commit(step.action) for _, _, step in _returns(steps))


def repeats_work(steps: Sequence[Performed]) -> bool:
    """Whether a control or a key that may commit something was used again without a new text to commit.

    Such a task did something twice, by mistake or for a list of things, so its words do not say how often.
    """
    return any(_is_commit(step.action) and (not _typed(steps[start + 1:end]) - _typed(steps[:start])
                                            or _is_redone(steps, start, end))
               for start, end, step in _returns(steps))


def loses_work(steps: Sequence[Performed], request: str) -> bool:
    """Whether a way round that is left out may have been what was asked for: it used a control that can
    commit something, or one the user named."""
    kept = {_done(step) for step in straightened(steps)}
    lost = [step for step in steps if _done(step) not in kept and not step.state]

    return any(_is_commit(step.action) or is_said(step.action.label, request) for step in lost)


def is_decided(steps: Sequence[Performed]) -> bool:
    """Whether every repeated step is known to belong there: it had new text to work on or led somewhere else."""
    for start, end, step in _returns(steps):
        has_text = bool(_typed(steps[start + 1:end]))
        leads_elsewhere = set(step.appeared) != set(steps[start].appeared)
        if _is_commit(step.action) and _is_redone(steps, start, end):
            return False
        is_switched = bool(step.state) and step.action.kind != "tab"
        if _is_commit(step.action) and (is_switched or not (has_text or leads_elsewhere)):
            return False

    return True


def _returns(steps: Sequence[Performed]) -> list[tuple[int, int, Performed]]:
    """Each step that was taken before, with the place of the last time and its own, unless one follows the other."""
    last: dict[tuple[str, str], int] = {}
    found = []
    for place, step in enumerate(steps):
        earlier = last.get(_done(step), place)
        last[_done(step)] = place
        if place - earlier > 1:
            found.append((earlier, place, step))

    return found


def _is_redone(steps: Sequence[Performed], start: int, end: int) -> bool:
    """Whether all that was typed between two uses of a control was also typed before or after them."""
    between = _typed(steps[start + 1:end])

    return bool(between) and between <= _typed(steps[:start]) | _typed(steps[end + 1:])


def _done(step: Performed) -> tuple[str, str]:
    return step.app, step.action.line()


def _is_commit(action: Action) -> bool:
    if action.verb == "key":
        return action.text not in KEYS_THAT_MOVE

    return action.verb in ("press", "open", "menu") and action.kind not in PLACE_KINDS


def _typed(steps: Sequence[Performed]) -> set[str | None]:
    return {step.action.text for step in steps if step.action.verb == "type"}


def _is_back_at(earlier: Performed, step: Performed) -> bool:
    return _done(earlier) == _done(step) and bool(step.appeared) and set(earlier.appeared) == set(step.appeared)


def _leaves_nothing(between: Sequence[Performed], rest: Sequence[Performed]) -> bool:
    """Whether steps may be left out: they only moved around, or typed what was typed again later."""
    typed_later = _typed(rest)

    return bool(between) and all(
        step.action.verb in PASSING_VERBS and (not step.state or step.action.kind == "tab")
        and (step.action.verb != "type" or step.action.text in typed_later) for step in between)


def _is_replaced(earlier: Performed, step: Performed) -> bool:
    """Whether the next step on the same control does all that this one did."""
    one, other = earlier.action, step.action
    if not one.kind or (earlier.app, one.kind, one.label) != (step.app, other.kind, other.label):
        return False
    if other.verb == "type":
        is_overwritten = one.verb == "type" and one.kind in ONE_LINE_FIELDS
        return is_overwritten or (one.verb in ("press", "focus") and not earlier.appeared)

    is_idle = one.kind in ROW_KINDS and not earlier.appeared
    return _done(earlier) == _done(step) and (is_idle or bool(earlier.state and step.state))
