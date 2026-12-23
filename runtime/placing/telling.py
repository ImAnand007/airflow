from __future__ import annotations

from . import words

PLACE = """\
What the picture shows goes on moving while you answer. When what was asked depends on what comes down in it, this Mac \
turns it, brings it over its place and lets it go: say where to, never which keys or when. The action line for that is \
place #N x t, with the x that its middle goes over and t quarter turns to the right, 0 to 3, from how it is drawn now. A \
second pair is for the one that comes next. {places}Answer fast, with one place line and look only. Keys that were sent \
before for this came too late, so send none. If nothing that was asked depends on what comes down, act as always."""
ONLY_LOOK = "When nothing comes down but what was asked is not over, reply look alone. "
PLACES = """\
This Mac worked out from the drawing where it fits now, the lowest and most level pile first, so a good reply is any one \
of these lines, or your own if you see a better place, and look under it:
{lines}
"""


def is_told(note: str) -> bool:
    """Whether the note of a picture says what comes down in it and where it fits."""
    return words.COMES_DOWN.split("{")[0] in note


def hint(note: str) -> str:
    """How to answer a picture of what comes down, with the lines its note has for it."""
    lines = [line.split(":")[0] for line in note.splitlines() if line.startswith("place #")]

    return PLACE.format(places=PLACES.format(lines="\n".join(lines)) if lines else ONLY_LOOK)
