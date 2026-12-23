from __future__ import annotations

from dataclasses import dataclass

LONGEST_WAIT_IN_SECONDS = 10.0       # one `wait 0.8` of a reply
LONGEST_SERIES_IN_SECONDS = 20.0     # every wait of a reply together: past it, the screen is seen again first
WAIT_STEP_IN_SECONDS = 0.05          # how often a wait looks at the stop
LEAD_IN_SECONDS = 0.15               # a wait ends this early, for the look at the window before the next line

# What tells a surface that moves by itself from a caret, a clock, a spinner or an effect that ends.
RECENT_IN_SECONDS = 1.5              # it still moves in the last views before the reply
LEAST_STEPS = 3
FIRST_LOOK_IN_SECONDS = 0.6          # what the first turn of an open-ended task may spend to see whether it moves
SECOND_LOOK_IN_SECONDS = 0.9         # and more when something did, as a slow thing takes this long to go far enough
SHARE_OF_STEPS = 0.3                 # a clock moves in one of five views, a falling piece in two
LEAST_TRAVEL_IN_POINTS = 100         # a spinner and a caret stay in their place
LEAST_AREA_IN_POINTS = 1200
MOST_BETWEEN_STEPS_IN_POINTS = 40    # from one view to the next, for a small thing that goes on its way
LEAST_WAY_OF_A_TRACK_IN_POINTS = 24  # a clock, a spinner and a caret are drawn again closer than this to where they were

MOST_TURNS_ON_ONE_READ = 1           # turns after a read whose pictures are taken with no new walk of the tree
MOST_TURNS_STEERED_ON_ONE_READ = 4   # while its thing is steered, as the walk takes longer than it has until a wall
FIRST_REPLY_IN_SECONDS = 1.0         # until one was timed in the task
FIRST_MEASURE_IN_SECONDS = 0.6       # and then to know where it goes
REPLIES_MEASURED = 3                 # the last replies of the task, whose mean says how long one takes here

# The smaller earlier pictures that go under a picture of what moves.
EARLIER_AGES_IN_SECONDS = (0.5, 1.0)
YOUNGEST_AGE_IN_SECONDS = 0.25       # closer than this, too little has moved to read a speed from it
OLDEST_AGE_IN_SECONDS = 3.0
MOST_PICTURES_KEPT = 12
SHRINK = 2

# What tells how a thing moves in the small views of a window.
LONGEST_REEL_IN_SECONDS = 3.0
LEAST_SHOTS = 4                      # of one thing, that agree on the way and the speed
LEAST_SPAN_IN_SECONDS = 0.35
LEAST_APART_IN_SECONDS = 0.06        # two views closer than this show one step of a scene in two halves
LEAST_LEVELS_APART = 24              # from what is behind it: less is a shade, or what the compression leaves
LEAST_AREA_IN_PIXELS = 3.0           # of a small view
LEAST_WAY_IN_POINTS = 20
MOST_MOVERS = 3                      # told to the planner
MOST_THINGS = 40                     # more than this at once are a scene and not a few things in it
LARGEST_SHARE_OF_WINDOW = 0.12       # more than this that is new at once is a scene that scrolls
LEAST_ALIKE_IN_A_SCROLL = 5          # this many things with one speed are one scene

BETWEEN_TURNS_PACE_IN_SECONDS = 0.15   # the views taken while the next turn opens, which its picture is measured with
LONGEST_BETWEEN_TURNS_IN_SECONDS = 3.0
SENDING_IN_SECONDS = 0.15              # from a line that arrives to the event it sends, as measured in live tasks

# A wait for a place: `wait #1 350 729`.
LONGEST_RESTLESS_IN_SECONDS = 1.5
HALF_PLACE_IN_POINTS = 8                       # looked at on each side of the point
HALF_PLACE_ACROSS_IN_POINTS = 12               # more, across the way of what is known to go there
PAUSE_BETWEEN_LOOKS_IN_SECONDS = 0.015
SENDING_LAG_IN_SECONDS = 0.02                  # from the look that shows it to the event of the next line
SECONDS_A_LOOK = 0.04                          # until one was timed here
MOST_LOOKS_MISSED = 3                          # in a row: one may fail while the window server is busy
FRESH_IN_SECONDS = 0.5                         # the watch saw the window this long ago at most, or it is asked again


@dataclass(frozen=True)
class PlaceLimits:
    quiet_in_seconds: float = 6.0        # a quiet window may have changed in another place: the planner looks again
    watched_in_seconds: float = 16.0     # on watch there is nothing else to do, and the next line is ready to run
    moving_in_seconds: float = 8.0       # what moves gets there soon or goes elsewhere
