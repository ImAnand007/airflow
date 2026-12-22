from __future__ import annotations

LONGEST_WAIT_IN_SECONDS = 10.0       # one `wait 0.8` of a reply
LONGEST_SERIES_IN_SECONDS = 20.0     # every wait of a reply together: past it, the screen is seen again first
WAIT_STEP_IN_SECONDS = 0.05          # how often a wait looks at the stop
LEAD_IN_SECONDS = 0.15               # a wait ends this early, for the look at the window before the next line
