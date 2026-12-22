from __future__ import annotations

LONGEST_WAIT_IN_SECONDS = 10.0       # one `wait 0.8` of a reply
LONGEST_SERIES_IN_SECONDS = 20.0     # every wait of a reply together: past it, the screen is seen again first
WAIT_STEP_IN_SECONDS = 0.05          # how often a wait looks at the stop
LEAD_IN_SECONDS = 0.15               # a wait ends this early, for the look at the window before the next line

# What tells a surface that moves by itself from a caret, a clock, a spinner or an effect that ends.
RECENT_IN_SECONDS = 1.5              # it still moves in the last views before the reply
LEAST_STEPS = 3
SHARE_OF_STEPS = 0.3                 # a clock moves in one of five views, a falling piece in two
LEAST_TRAVEL_IN_POINTS = 100         # a spinner and a caret stay in their place
LEAST_AREA_IN_POINTS = 1200

MOST_TURNS_ON_ONE_READ = 1           # turns after a read whose pictures are taken with no new walk of the tree
REPLIES_MEASURED = 3                 # the last replies of the task, whose mean says how long one takes here

# The smaller earlier pictures that go under a picture of what moves.
EARLIER_AGES_IN_SECONDS = (0.5, 1.0)
YOUNGEST_AGE_IN_SECONDS = 0.25       # closer than this, too little has moved to read a speed from it
OLDEST_AGE_IN_SECONDS = 3.0
MOST_PICTURES_KEPT = 12
SHRINK = 2
