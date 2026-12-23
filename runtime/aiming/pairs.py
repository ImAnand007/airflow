from __future__ import annotations

from dataclasses import replace

from .hanging import Field, held_up
from .limits import MOST_SHOTS_TOLD
from .shots import ENOUGH_ALIKE, Shot, group_at, shots_in

SHARE_OF_THE_SECOND = 0.8            # what comes first is surer


def pairs_in(field: Field) -> list[tuple[Shot, Shot | None]]:
    """The ways of what is held, each with the best one after it of what comes next, the best two first.

    Two are the better the more goes with them, and the fewer shots what they leave still needs.
    """
    pairs = [_with_the_next(field, shot) for shot in shots_in(field)]

    return [pair for _, pair in sorted(pairs, key=lambda each: each[0], reverse=True)[:MOST_SHOTS_TOLD]]


def _with_the_next(field: Field, shot: Shot) -> tuple[float, tuple[Shot, Shot | None]]:
    """The best way of what comes next after a shot, and how good both are together."""
    left = after(field, shot)
    following = shots_in(left) if left.discs and field.following is not None else []
    worths = [SHARE_OF_THE_SECOND * each.worth - _still_needed(after(left, each)) for each in following]
    if not worths:
        return shot.worth - _still_needed(left), (shot, None)

    best = max(range(len(worths)), key=worths.__getitem__)

    return shot.worth + worths[best], (shot, following[best])


def _still_needed(field: Field) -> int:
    """How many shots it takes at least for all to go, where what hangs only from others goes with them."""
    everything, groups = set(range(len(field.discs))), []
    left = set(everything)
    while left:
        disc = field.discs[next(iter(left))]
        groups.append(group_at(replace(field, loaded=disc), disc.middle))
        left -= groups[-1]
    falls = set().union(*(everything - group - held_up(field.discs, everything - group, field.top) for group in groups))

    return sum(max(1, ENOUGH_ALIKE + 1 - len(group)) for group in groups if not group <= falls)


def after(field: Field, shot: Shot) -> Field:
    """What hangs after a shot, as far as it can be told: what goes in most surfaces of this kind is taken to be gone."""
    group = group_at(field, shot.lands)
    held = replace(field.loaded, color=field.following.color) if field.following is not None else field.loaded
    if len(group) < ENOUGH_ALIKE:
        return replace(field, discs=(*field.discs, replace(field.loaded, middle=shot.lands)), loaded=held, following=None)

    left = held_up(field.discs, set(range(len(field.discs))) - group, field.top)

    return replace(field, discs=tuple(field.discs[number] for number in sorted(left)), loaded=held, following=None)
