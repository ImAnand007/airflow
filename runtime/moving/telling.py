from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from .. import clicktrail, pictureencoding
from . import words
from .earlier import Shown, strip_of

if TYPE_CHECKING:
    from ..look import Picture

MOVES = "What it shows moves by itself."
REPLY_TIME = "The first line of a reply runs here about {seconds:.1f} s after the picture was taken."
EARLIER = ("Under it are smaller earlier pictures of it, each with how long before this one it was taken: compare them "
           "for what moves, which way and how fast.")
PLAN_AHEAD = (
    "What the picture shows goes on moving while you answer: act for where things will be when your first line runs, not "
    "for where they are. Your lines run one right after the other. wait #N x y holds the line under it until what is "
    "drawn at that point changes, so the line runs the moment something gets there. wait 1.5 waits 1.5 seconds before the "
    "next one, for a line that has to run later: a distance divided by its speed. Before the first line it counts from the "
    "picture. Send a key that sets a direction or a state once, as it goes on by itself, and one that moves something a "
    "step once for each step. Answer fast, with action lines only: one short series, at most six, and end it with look. "
    "If nothing that was asked depends on what moves, act as always.")
STEER = """\
What the picture shows goes on moving while you answer, so plan from where the note says that it is when your first line \
runs, not from where you see it. First write the plan in one short line. It begins with # and those words of the note, \
front, point and way; then comes the place to take it to for what was asked, its exact point read off the red numbers, \
and where each key is due. Then the action lines. wait #N x y holds the line under it until something gets to that \
point, so the line runs right then. For example, for a front that is at X Y going down and has to get to TX TY, further \
down and at its right, with keys that set its way:
# front at X Y going down; to TX TY: right at X TY
wait #N X TY
key right
look
A point it has passed by then never comes. When it is past TY, or goes away from the place, send only the key that turns \
it to the side where the place is, with no wait before it, and look. wait 1.5 waits 1.5 seconds instead. Send a key that \
sets a direction or a state once: it goes on by itself. At most six action lines, and end them with look. If nothing \
that was asked depends on what moves, act as always."""


def told(picture: Picture, earlier: list[Shown], reply_in_seconds: float | None, measured: str = "") -> Picture:
    """The planner's copy of a picture of what moves by itself: that it does, how it moved and how long a reply takes.

    Args:
        picture: The picture of the window as it is now.
        earlier: The small ones that go under it.
        reply_in_seconds: How long after a picture the first line of a reply has run here.
        measured: What was measured of what moves (runtime/moving/words.py).
    """
    image = picture.image() if earlier else None
    seconds = REPLY_TIME.format(seconds=reply_in_seconds) if reply_in_seconds is not None else ""
    note = " ".join(filter(None, (MOVES, seconds, EARLIER if image is not None else "", measured)))
    if image is None:
        return replace(picture, motion_note=note)

    data_url = pictureencoding.encode_jpeg_data_url(pictureencoding.with_strip(image, strip_of(earlier)))

    return replace(picture, data_url=data_url, preview=None, motion_note=note)


def is_told(notes: Sequence[str] | None) -> bool:
    """Whether the picture's own note says that what it shows moves by itself: a page's text never does."""
    return clicktrail.has_picture(notes) and MOVES in notes[-1]


def hint(notes: Sequence[str] | None) -> str:
    """How to answer a picture of what moves by itself; an empty text for any other.

    What goes on evenly is steered at an exact moment, from where it was measured. What goes in steps leaves time: there
    a planner that is told of points and moments forgets what it was to do with the thing.
    """
    if not is_told(notes):
        return ""

    return STEER if words.tells_an_even_way(notes[-1]) else PLAN_AHEAD
