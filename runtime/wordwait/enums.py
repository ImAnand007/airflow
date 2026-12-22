from __future__ import annotations

from enum import StrEnum


class Mode(StrEnum):
    WORDS = "words"          # until a text that was not there has all the words
    GONE = "gone"            # until no text has them all
    ENABLED = "enabled"      # until a control whose name has them all can be used


class Ending(StrEnum):
    CAME = "came"
    ALREADY = "already"      # it was so when the wait began
    NEWS = "news"            # something else came, for the planner to judge
    NEVER = "never"
    LOST = "lost"            # another window or page is in front
    STOPPED = "stopped"
