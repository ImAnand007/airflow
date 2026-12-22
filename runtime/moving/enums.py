from __future__ import annotations

from enum import Enum, auto


class Ending(Enum):
    CAME = auto()            # what was drawn at the place changed
    NEVER = auto()           # it did not, for as long as a wait lasts
    PASSED = auto()          # what moves there had gone by before the wait began
    RESTLESS = auto()        # it changes all the time, which tells nothing
    UNSEEN = auto()          # the place cannot be looked at
    LOST = auto()            # another window, or another page, is in front
    STOPPED = auto()
