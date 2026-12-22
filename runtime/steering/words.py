from __future__ import annotations

from collections.abc import Sequence

from .enums import Outcome
from .schema import WAYS, Ended

GOT_THERE = "it got to {done} of {asked} points"
WHY_NOT = {
    Outcome.GONE: "what was at {point} went away before it got there",
    Outcome.CLOSED: "no free way to {point} was seen",
    Outcome.DEAF: "it does not turn with the arrow keys",
    Outcome.STILL: "it stopped moving or is gone, and did not get to {point}",
    Outcome.NOTHING: "nothing was seen to go along by itself, so no key was sent",
    Outcome.LATE: "it did not get to {point} in time",
    Outcome.UNSEEN: "the window cannot be looked at",
    Outcome.LOST: "the window changed",
}
WHERE = "its front was then at {point} going {way}"
OFF_THE_SURFACE = "a point is outside the surface"


def told(ended: Sequence[Ended], points: Sequence[tuple[int, int]], front: tuple[int, int] | None) -> str:
    """What the planner is told of a steering: how many points were reached, why not all, and where the mover is.

    Args:
        ended: How each leg ended, up to the last one that began.
        points: The points that were asked for, in the picture.
        front: Where its front was at the end, in the picture.
    """
    last = ended[-1]
    reached = sum(each.outcome is Outcome.REACHED for each in ended)
    missed = [WHY_NOT[each.outcome].format(point="{} {}".format(*point))
              for each, point in zip(ended, points, strict=False) if each.outcome in WHY_NOT]
    where = WHERE.format(point="{} {}".format(*front), way=WAYS[last.way]) if front and last.way else ""

    return "; ".join(filter(None, (GOT_THERE.format(done=reached, asked=len(points)), *missed, where)))
