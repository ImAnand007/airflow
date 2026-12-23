from __future__ import annotations

from collections.abc import Sequence

from .aimer import Aimed
from .enums import Outcome
from .shots import Shot

Named = tuple[int, int]              # a point of the picture

AIMED = "it points to {point} now, {off}"
WHY_NOT = {
    Outcome.SHORT: "it turns no further towards {point}, and is left {off}",
    Outcome.LATE: "it did not come to rest at {point} in time, and is left {off}",
    Outcome.NOTHING: "nothing was seen to turn around {middle} with the left and right keys",
    Outcome.UNSEEN: "the window cannot be looked at",
    Outcome.LOST: "the window changed",
    Outcome.STOPPED: "it was stopped",
}
OFF = "{degrees:.0f} degrees to the {side} of it"
EXACTLY = "to within a degree"
OFF_THE_SURFACE = "a point is outside the surface"

HOLDS = ("Read on this Mac: what turns around {middle} holds something round, and {number} round things of about its size are "
         "drawn ahead of it.")
STILL_HELD = "The last key did not let it go."
LETS_GO = "Under the line that aims write key {key}."
REACHED = "Where it can go to touch its own color, on a straight way or off one side wall:"
NOT_REACHED = "No way to its own color was found. Where it can go to lie furthest up:"
EFFECT = "comes to lie at {lands}{bounce}{alike}{hanging}"
BOUNCE = " off the wall"
ALIKE = ", touches {alike} of its color"
HANGING = ", {hanging} more touch the top only through those"


def told(aimed: Aimed, middle: Named, point: Named) -> str:
    """What the planner is told of a line that aims: whether it points there, or where it is left."""
    named = {"point": _point(point), "middle": _point(middle), "off": _off(aimed.off or 0.0)}

    return (AIMED if aimed.outcome is Outcome.AIMED else WHY_NOT[aimed.outcome]).format(**named)


def of(shots: Sequence[Shot], lines: Sequence[str], places: Sequence[Named], held: tuple[Named, int],
       key: str = "") -> str:
    """What was read of the drawing ahead of something that lets go what it holds, for the note of a picture.

    Args:
        shots: Where it can go.
        lines: The line that aims for each of them.
        places: Where each comes to lie, in the picture.
        held: Where the middle of what turns is in the picture, and how many round things are ahead of it.
        key: What is told of the key that lets it go.
    """
    middle, number = held
    space = " ".join(filter(None, (HOLDS.format(middle=_point(middle), number=number), key)))
    if not shots:
        return space

    listed = [f"{line}: {_effect(shot, place)}" for shot, line, place in zip(shots, lines, places, strict=True)]

    return "\n".join((f"{space} {REACHED if shots[0].alike else NOT_REACHED}", *listed))


def key_told(key: str, *, is_still_held: bool) -> str:
    """Which key to send once it is aimed, and that the last one did nothing when it did."""
    return " ".join(filter(None, (STILL_HELD if is_still_held else "", LETS_GO.format(key=key))))


def key_in(note: str) -> str:
    """The key that a note tells to send, or an empty text."""
    before, _, after = LETS_GO.partition("{key}")
    told = note.rpartition(before)[2] if before in note else ""

    return told.partition(after)[0]


def _effect(shot: Shot, place: Named) -> str:
    return EFFECT.format(lands=_point(place), bounce=BOUNCE if shot.has_bounce else "",
                         alike=ALIKE.format(alike=shot.alike) if shot.alike else "",
                         hanging=HANGING.format(hanging=shot.hanging) if shot.hanging else "")


def _off(off: float) -> str:
    return EXACTLY if abs(off) < 1 else OFF.format(degrees=abs(off), side="right" if off > 0 else "left")


def _point(point: Named) -> str:
    return "{} {}".format(*point)
