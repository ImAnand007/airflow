from __future__ import annotations

from collections.abc import Sequence

import numpy

from .enums import Outcome
from .fits import Fit
from .pile import gaps, heights
from .plan import Plan
from .schema import Ended, Shape

DONE = "{done} of {asked} landed where asked"
WHY_NOT = {
    Outcome.ELSEWHERE: "the one for {x} came down in another place",
    Outcome.BLOCKED: "the one for {x} did not get there: something, or the side, is in its way",
    Outcome.DEAF: "it does not answer to the arrow keys",
    Outcome.OTHER: "what came down for {x} was of another shape than the one it was named for",
    Outcome.TOO_LATE: "the one for {x} had landed by itself before it got there",
    Outcome.NOTHING: "nothing was seen to come down for {x}, so no key was sent for it",
    Outcome.UNSEEN: "the window cannot be looked at",
    Outcome.LOST: "the window changed",
}
INSTEAD = ("{instead} placed where the pile stays lowest and most level instead, as what this line was planned for had landed "
           "before it ran")
ROWS_GONE = "full rows that went: {rows}"
PILE = "the pile by column now, left to right: {heights}"
OFF_THE_SURFACE = "the place is outside the surface"

COMES_DOWN = "Read on this Mac: things come down one after another in a space of {columns} columns and {rows} rows, from x {left} to {right}."
STANDS = "The pile by column, left to right, is {heights} rows high, with {gaps} empty cells covered."
KEPT = "Since your last line this Mac placed {kept} that would have landed before your answer, for the lowest and most level pile."
SHAPES = "Now comes {now}{then}."
THEN = ", and after it {then}"
NOTHING_NOW = "Nothing was seen to come down just now."
PLACES = "Where {what} be let go, the lowest and most level pile first:"
ONE, BOTH = "it can", "both can"
EFFECT = "{rows}, {gaps}, the pile {height} rows high"


def told(ended: Sequence[Ended], places: Sequence[tuple[int, int]], pile: numpy.ndarray | None) -> str:
    """What the planner is told of a line that places: how many landed where asked, why not all, and the pile.

    Args:
        ended: How each one ended, up to the last one that began.
        places: The x and the quarter turns of each, as the line had them.
        pile: Which cells are taken now, when that is known.
    """
    landed = [each for each in ended if each.outcome is Outcome.LANDED]
    instead = sum(each.is_instead for each in landed)
    missed = [WHY_NOT[each.outcome].format(x=f"x {place[0]}") for each, place in zip(ended, places, strict=False)
              if each.outcome in WHY_NOT]
    rows = sum(each.rows_gone for each in ended)
    gone = ROWS_GONE.format(rows=rows) if landed else ""
    other = INSTEAD.format(instead=instead) if instead else ""
    stands = PILE.format(heights=" ".join(map(str, heights(pile)))) if pile is not None else ""

    return "; ".join(filter(None, (DONE.format(done=len(landed) - instead, asked=len(places)), other, *missed, gone, stands)))


def of(plan: Plan, sides: tuple[int, int], lines: Sequence[str], kept: int = 0) -> str:
    """What was read of a space in which things come down, and where the next ones fit, for the note of a picture.

    Args:
        plan: What a line can place now.
        sides: The x of the left and of the right side of the space, in the picture.
        lines: The line for each place of the plan.
        kept: How many were placed on this Mac since the last line, as they would have landed before an answer.
    """
    rows, columns = plan.pile.shape
    shapes = [drawn(shape) for shape in plan.shapes]
    then = THEN.format(then=shapes[1]) if len(shapes) > 1 else ""
    comes = SHAPES.format(now=shapes[0], then=then)
    told_places = [f"{line}: {_effect(fits)}" for line, fits in zip(lines, plan.places, strict=True)]
    stands = STANDS.format(heights=" ".join(map(str, heights(plan.pile))), gaps=gaps(plan.pile))
    places = PLACES.format(what=BOTH if then else ONE) if told_places else ""

    return "\n".join((" ".join(filter(None, (COMES_DOWN.format(columns=columns, rows=rows, left=sides[0], right=sides[1]),
                                             KEPT.format(kept=kept) if kept else "", stands, comes, places))), *told_places))


def of_nothing(pile: numpy.ndarray | None, sides: tuple[int, int], placed: int) -> str:
    """What is told of such a space while nothing comes down in it that can be placed."""
    if pile is None:
        return ""

    rows, columns = pile.shape
    space = COMES_DOWN.format(columns=columns, rows=rows, left=sides[0], right=sides[1])
    stands = STANDS.format(heights=" ".join(map(str, heights(pile))), gaps=gaps(pile))

    return " ".join(filter(None, (space, KEPT.format(kept=placed) if placed else "", stands, NOTHING_NOW)))


def drawn(shape: Shape) -> str:
    """A shape row by row, from the top: ".#. ###"."""
    return " ".join("".join("#" if is_taken else "." for is_taken in row) for row in shape)


def _effect(fits: tuple[Fit, Fit | None]) -> str:
    known = [fit for fit in fits if fit is not None]
    rows, made = sum(fit.rows_gone for fit in known), sum(max(0, fit.gaps_made) for fit in known)

    return EFFECT.format(rows=f"{rows} full row{'s' if rows != 1 else ''}", gaps=f"{made} new gap{'s' if made != 1 else ''}",
                         height=max(heights(known[-1].after)))
