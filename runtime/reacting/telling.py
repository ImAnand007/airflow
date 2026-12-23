from __future__ import annotations

from collections.abc import Sequence

from .. import clicktrail
from ..actionwords import COLORS
from ..aiming import telling as aiming
from ..moving import telling as moving
from .asked import Asked, asked_for

THINGS = """\
When what was asked is to click things that come up one after another, this Mac clicks them, far sooner than you could \
answer. hit #N x y clicks each thing that looks like the one drawn at x y, at any place of the picture, the moment it \
shows, until no more come. x y is the middle of one that shows now. hit #N x y times 30 ends after 30. \
When they come in one part of the picture and others that look the same are around it, hit #N x y x1 y1 x2 y2 keeps to \
the box between two of its corners. When none shows \
yet, do first what makes one come, and look. For example:
hit #N x y
look"""
COLOR = f"""\
When what was asked is to click one surface the moment it turns a color, this Mac does it, far sooner than you could \
answer. hit #N x y green clicks the point x y of that surface as soon as it is green; the color is one of \
{', '.join(COLORS)}. \
When a click starts each round, write that click and this line for every round in one reply. For two rounds:
press #N x y
hit #N x y green
press #N x y
hit #N x y green
look
To act on another place than the one that turns, use wait #N x y with that action under it."""
SAID = {Asked.THINGS: THINGS, Asked.COLOR: COLOR, Asked.EITHER: f"{THINGS}\n\n{COLOR}"}


def advice(request: str, language: str, notes: Sequence[str] | None) -> str:
    """How to click what shows up faster than an answer comes; empty when the request asks for nothing like it."""
    if not clicktrail.has_picture(notes) or moving.is_placed(notes) or aiming.has_ways(notes):
        return ""
    if moving.CANNOT.format(verb="hit") in notes[-1]:
        return ""

    asked = asked_for(request, language)

    return SAID[asked] if asked is not None else ""
