from __future__ import annotations

from enum import Enum, auto


class Outcome(Enum):
    AIMED = auto()
    SHORT = auto()           # it turns no further that way
    NOTHING = auto()         # nothing was seen to turn with the keys
    LATE = auto()            # it did not come to rest at the point in time
    UNSEEN = auto()          # the window cannot be looked at
    LOST = auto()            # another window, or another page, is in front
    STOPPED = auto()
