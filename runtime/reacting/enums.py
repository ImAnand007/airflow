from __future__ import annotations

from enum import Enum, auto


class Outcome(Enum):
    DONE = auto()            # as many times as were asked
    QUIET = auto()           # nothing new came for some seconds
    LATE = auto()            # the time for it ran out
    NOTHING = auto()         # nothing came at all
    ALIKE = auto()           # what is at the point cannot be told from what is behind it
    DEAF = auto()            # what was clicked stays as it is
    UNSEEN = auto()          # the window cannot be looked at
    LOST = auto()            # another window, or another page, is in front
    STOPPED = auto()
