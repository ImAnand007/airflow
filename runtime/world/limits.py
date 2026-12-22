from __future__ import annotations

from dataclasses import dataclass

MAX_SKILLS = 200
MAX_SKILLS_PER_APP = 60
MAX_STEPS = 40
MAX_REQUESTS = 200
MAX_EFFECTS_PER_APP = 120
MAX_COMMANDS_PER_APP = 120
MAX_CONTROLS = 12                 # controls listed for one effect, or expected by one skill
MAX_TEXT_CHARACTERS = 200         # a name, a description or a request
MAX_FILE_BYTES = 8_000_000
MAX_PAGES_SOUGHT = 6              # turned to find one row or link that is out of view
MAX_LINE_CHARACTERS = 80          # of each line that ran, in the account a failure gives


@dataclass(frozen=True)
class Patience:
    still: float                       # seconds to wait on a screen that holds still
    moving: float                      # seconds to wait at most on one that keeps changing


STEP = Patience(3.0, 10.0)
FIRST_STEP = Patience(1.0, 3.0)        # for a control that may never come on a screen that is ready: a cheap miss
EVIDENCE = Patience(2.0, 10.0)
HINT = Patience(2.0, 2.0)              # for a control that may be missing after a run that worked
POLL_SECONDS = 0.05
SETTLE_SECONDS = 0.6                # for a step to show, when the skill does not tell what it brings up
SEEK_AFTER_SECONDS = 0.3               # for the row of a first step, before a list that holds still is turned
STILL_AFTER_SECONDS = 1.0              # without a change for this long, a screen holds still
