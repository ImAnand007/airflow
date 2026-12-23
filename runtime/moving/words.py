from __future__ import annotations

from collections.abc import Iterable

from ..ground import inside
from ..perception.schema import Region
from .schema import Mover, Point

SPEED = " points a second."
MEASURED = "Measured on this Mac:"
MOVER = "something {width} wide and {height} high{place} goes {way}{steps} at {speed}" + SPEED + " {then}"
STEPS = " in steps"
AROUND = ", around {point} in the picture,"
THEN_FRONT = "When your first line runs, its front is at "
THEN = THEN_FRONT + "{point} going {way}."
THEN_GONE = "When your first line runs, it is out of the picture."
SLOWEST_SHARE = 0.25                 # of its speed: less than this along an axis is no way of its own


def of(movers: Iterable[Mover], shown: Region, pictured_at: float, runs_at: float) -> str:
    """What moves in a picture, where to and how fast, in points of the picture; empty when nothing was measured in it.

    A single thing is told only where it will be: told where it is as well, a planner that answers fast plans from there.

    Args:
        movers: What moves in the window.
        shown: The part of the screen the picture shows.
        pictured_at: When the picture was taken.
        runs_at: When the first line of the reply is to run.
    """
    told = [mover for mover in movers if inside(list(shown), mover.front_at(pictured_at))]
    if not told:
        return ""

    places = [AROUND.format(point=_point(mover.middle_at(pictured_at), shown)) if len(told) > 1 else "" for mover in told]

    return " ".join((MEASURED, *(_mover(mover, place, _then(mover, shown, runs_at))
                                 for mover, place in zip(told, places, strict=True))))


def tells_only_steps(note: str) -> bool:
    """Whether all that the note of a picture tells of goes in steps, with a rest between them."""
    in_steps = note.count(f"{STEPS} at ")

    return in_steps > 0 and in_steps == note.count(SPEED)


def _mover(mover: Mover, place: str, then: str) -> str:
    width, height = (round(side) for side in mover.size)

    return MOVER.format(width=width, height=height, place=place, way=_way(mover.velocity),
                        steps=STEPS if mover.goes_in_steps else "", speed=round(mover.speed), then=then)


def _then(mover: Mover, shown: Region, runs_at: float) -> str:
    front = mover.front_at(runs_at)
    if not inside(list(shown), front):
        return THEN_GONE

    return THEN.format(point=_point(front, shown), way=_way(mover.velocity))


def _point(point: Point, shown: Region) -> str:
    return f"{round(point[0] - shown[0])} {round(point[1] - shown[1])}"


def _way(velocity: Point) -> str:
    across, down = velocity
    least = SLOWEST_SHARE * max(abs(across), abs(down))
    said = [word for speed, word in ((across, "right" if across > 0 else "left"), (down, "down" if down > 0 else "up"))
            if abs(speed) >= least]

    return " and ".join(said)
