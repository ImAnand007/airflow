from __future__ import annotations

from enum import Enum, auto


class Outcome(Enum):
    REACHED = auto()
    GONE = auto()            # what was at the point went away before it got there
    CLOSED = auto()          # no free way to the point
    DEAF = auto()            # it does not turn with the arrow keys
    STILL = auto()           # it moves no more, or is not there any more
    NOTHING = auto()         # nothing was found that moves by itself
    LATE = auto()            # the time for it ran out
    UNSEEN = auto()          # the window cannot be looked at
    LOST = auto()            # another window, or another page, is in front
    STOPPED = auto()
