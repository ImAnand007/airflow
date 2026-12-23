from __future__ import annotations

import re
from collections.abc import Sequence

from .. import clicktrail
from ..moving import telling
from ..moving.words import MEASURED
from . import words
from .enums import Outcome

AIM = """\
When what was asked depends on something that points somewhere and turns with the left and right keys, as a launcher or a \
needle does, this Mac turns it: never count those keys. aim #N X Y TX TY turns what turns around the point X Y until it \
points to TX TY. X Y is the middle it turns around, not its tip. For a way that goes by a side wall, TX TY is the point of \
the wall to meet first. Under it goes the key that lets go, if there is one. For example:
aim #N X Y TX TY
key space
look"""
WAYS = """\
What was asked depends on what turns with the left and right keys here, and this Mac turns it: never count those keys. \
{lines}Under each line that aims goes {key}. aim #N X Y TX TY points what turns around X Y to TX TY, for a way of your own."""
LINES = """\
Where what it holds can go, and after it what comes next, was worked out from the drawing, the best first. So a good reply is \
all the lines of one of these, as they are, with look after them:
{lines}
Right before each one goes this Mac looks again, and takes the best way there is then if the one of the line is not open.
"""
AGAIN = """\
Nothing was seen to turn there the last time, although this Mac tried both keys and a click on it. Look at where the middle \
of what turns is now, and send the line that aims again with that point. Do not steer it: it does not go along by itself."""
KEYS = """\
Clicks on the drawing brought nothing that was asked, so do not click there again: a drawing like this answers to keys \
instead. When something in it points somewhere, use the line that aims, below. When nothing does, send one key (left, right, \
up, down, space or enter) and look at what it does."""
SAME_PLACE_IN_POINTS = 25
FOUND_NOTHING = words.WHY_NOT[Outcome.NOTHING].split("{")[0]
NOTHING_THERE = "Nothing changed at that point"
CLICK = re.compile(r"^(?:press|open) #\d+ (?P<x>\d+) (?P<y>\d+)")
KEY = re.compile(r"^(?:key|aim|steer|place) ")
SOME_CLICKS = 2


def is_told(note: str) -> bool:
    """Whether the note of a picture says where what is held in it can go."""
    return words.HOLDS.split("{")[0] in note


def has_ways(notes: Sequence[str] | None) -> bool:
    """Whether what turns in the window of a picture was aimed before, and the note says where what it holds can go."""
    return clicktrail.has_picture(notes) and is_told(notes[-1])


def keeps_to_aiming(history: Sequence[str], notes: Sequence[str] | None) -> bool:
    """Whether what the request is about turns in its place and does not go along by itself: then nothing is to be steered.

    A line that aims was sent, and it found something, or nothing was measured to go along in the window.
    """
    if has_ways(notes):
        return True
    if notes and telling.CANNOT.format(verb="aim") in notes[-1]:
        return False

    has_mover = notes is not None and bool(notes) and any(mark in notes[-1] for mark in (telling.STEERED, MEASURED))

    return bool(_aims(history)) and not (_found_nothing(history) and has_mover)


def _aims(history: Sequence[str]) -> list[str]:
    return [line for line in history if line.startswith("aim #")]


def _found_nothing(history: Sequence[str]) -> bool:
    return bool(aims := _aims(history)) and FOUND_NOTHING in aims[-1]


def advice(history: Sequence[str], notes: Sequence[str] | None, is_activity: bool) -> str:
    """How to aim in the window of a request, or what else to try where clicks get nowhere; empty when neither is of use.

    Args:
        history: What was done, each line with what came of it.
        notes: The notes of the turn, the one of the picture last.
        is_activity: Whether the request is an open-ended one, whose window says little of what it takes.
    """
    if not clicktrail.has_picture(notes) or telling.is_placed(notes) or telling.CANNOT.format(verb="aim") in notes[-1]:
        return ""
    if has_ways(notes):
        return _ways(notes[-1])
    if keeps_to_aiming(history, notes):
        return f"{AGAIN}\n\n{AIM}" if _found_nothing(history) else AIM
    if telling.STEERED in notes[-1]:
        return ""
    if not is_activity or any(line.startswith("steer #") for line in history):
        return ""

    return f"{KEYS}\n\n{AIM}" if clicks_got_nowhere(history) else AIM


def clicks_got_nowhere(history: Sequence[str]) -> bool:
    """Whether a drawing was clicked at one place again, or with nothing to show for it, and no key was ever sent."""
    clicks = [(int(click["x"]), int(click["y"])) for line in history if (click := CLICK.match(line))]
    if len(clicks) < SOME_CLICKS or any(KEY.match(line) for line in history):
        return False

    is_again = any(max(abs(x - other_x), abs(y - other_y)) <= SAME_PLACE_IN_POINTS
                   for (x, y), (other_x, other_y) in zip(clicks, clicks[1:], strict=False))

    return is_again or sum(NOTHING_THERE in line for line in history) >= SOME_CLICKS


def _ways(note: str) -> str:
    key, options = words.key_in(note), words.lines_in(note)
    lets_go = f"key {key}" if key else "key space"
    listed = "\n\n".join("\n".join(f"{line}\n{lets_go}" for line in option) for option in options)

    return WAYS.format(lines=LINES.format(lines=listed) if options else "",
                       key=f"the line key {key}, which lets go here" if key else "the key that lets go, as it worked before")
