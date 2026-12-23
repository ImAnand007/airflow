from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from .. import clicktrail, pictureencoding
from ..placing import telling as placed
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
STEERED = "What moves in it turns with the arrow keys, and this Mac steers it."
CANNOT = "This Mac can no longer {verb} here."
STEPPED = "What moves in it goes in steps, with a rest between them."
STEER = """\
What the picture shows goes on moving while you answer. When what was asked is to take something that goes along by itself \
and turns with the arrow keys to a place or to another thing, this Mac steers it: say where to, never which keys or when. \
steer #N x y sends the arrow keys that take its front to that point, around what is in its way, and then keeps it out of \
harm until your next line. For what it has to reach, x y is its exact middle, read off the red numbers. With several, put \
all their points in one line, in the order to take them. For example, for one thing at TX TY and another at UX UY:
steer #N TX TY UX UY
look
Answer fast, with that line and look only. For what moves but does not turn with those keys, act for where it will be, and \
not for where it is: wait #N x y holds the line under it until something gets to that point, and wait 1.5 waits 1.5 \
seconds. If nothing that was asked depends on what moves, act as always."""


def told(picture: Picture, earlier: list[Shown], reply_in_seconds: float | None, measured: str = "") -> Picture:
    """The planner's copy of a picture of what moves by itself: that it does, how it moved and how long a reply takes.

    Args:
        picture: The picture of the window as it is now.
        earlier: The small ones that go under it.
        reply_in_seconds: How long after a picture the first line of a reply has run here.
        measured: What was measured of what moves (runtime/moving/words.py), or what else is known of it.
    """
    image = picture.image() if earlier else None
    seconds = REPLY_TIME.format(seconds=reply_in_seconds) if reply_in_seconds is not None else ""
    note = " ".join(filter(None, (MOVES, seconds, EARLIER if image is not None else "",
                                  measured)))
    if image is None:
        return replace(picture, motion_note=note)

    data_url = pictureencoding.encode_jpeg_data_url(pictureencoding.with_strip(image, strip_of(earlier)))

    return replace(picture, data_url=data_url, preview=None, motion_note=note)


def is_told(notes: Sequence[str] | None) -> bool:
    """Whether the picture's own note says that what it shows moves by itself: a page's text never does."""
    return clicktrail.has_picture(notes) and MOVES in notes[-1]


def is_placed(notes: Sequence[str] | None) -> bool:
    """Whether the note also has the places where what comes down in the picture fits, worked out on this Mac."""
    return is_told(notes) and placed.is_told(notes[-1])


def hint(notes: Sequence[str] | None) -> str:
    """How to answer a picture of what moves by itself; an empty text for any other.

    What goes along is steered by this Mac to the points the planner names, also while it could not be measured or is
    about to leave the picture. What goes in steps leaves time: there a planner that is told of points forgets what it
    was to do with the thing. Where steering failed in this request, the planner plans ahead by itself.
    """
    if not is_told(notes):
        return ""

    if placed.is_told(notes[-1]):
        return placed.hint(notes[-1])

    is_for_keys = STEPPED in notes[-1] or words.tells_only_steps(notes[-1]) or CANNOT.format(verb="steer") in notes[-1]

    return PLAN_AHEAD if is_for_keys else STEER
