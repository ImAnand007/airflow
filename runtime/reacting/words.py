from __future__ import annotations

from .enums import Outcome
from .schema import Ended

CLICKED = "clicked {clicked}, {gone} went away"
DELAY = "; median {milliseconds:.0f} ms to click"
WHY = {
    Outcome.DONE: "",
    Outcome.QUIET: "; then nothing new came",
    Outcome.LATE: "; then its time ran out",
    Outcome.NOTHING: "nothing to click was seen to come, so nothing was clicked",
    Outcome.ALIKE: "nothing that stands out was seen at {point}: name a point on one of them",
    Outcome.DEAF: "; they stay after a click",
    Outcome.UNSEEN: "the window cannot be looked at",
    Outcome.LOST: "the window changed",
    Outcome.STOPPED: "it was stopped",
}
OFF_THE_SURFACE = "a point is outside the surface"
ONE_SURFACE = "clicked on {color}, times: {clicked}"


def told(ended: Ended, point: tuple[int, int], color: str = "") -> str:
    """What the planner is told of a line that hits: how many, how fast, and why it ended.

    Args:
        ended: How it went.
        point: The example or the surface, in the picture.
        color: What the surface had to turn, for a line that names a color.
    """
    why = WHY[ended.outcome].format(point="{} {}".format(*point))
    if not ended.clicked:
        return why.lstrip("; ") or WHY[Outcome.NOTHING]

    number = {"clicked": ended.clicked, "gone": min(ended.gone, ended.clicked), "color": color}
    says = (ONE_SURFACE if color else CLICKED).format(**number)
    delay = ended.usual_delay_in_seconds
    timed = DELAY.format(milliseconds=delay * 1000) if delay is not None else ""

    return says + timed + (why if why.startswith(";") or not why else f"; {why}")
