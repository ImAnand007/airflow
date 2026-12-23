from __future__ import annotations

from enum import Enum, auto


class Outcome(Enum):
    LANDED = auto()          # where it was asked
    ELSEWHERE = auto()       # it came down in another place
    BLOCKED = auto()         # what is there, or the side, is in its way
    DEAF = auto()            # it does not answer to the keys
    OTHER = auto()           # what comes down is not what the place was named for
    TOO_LATE = auto()        # it landed by itself before it was brought there
    NOTHING = auto()         # nothing was seen to come down
    UNSEEN = auto()          # the window cannot be looked at
    LOST = auto()            # another window, or another page, is in front
    STOPPED = auto()
