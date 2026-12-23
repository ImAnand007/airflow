from __future__ import annotations

MOST_TIMES = 100                     # that one line hits
LONGEST_HITTING_IN_SECONDS = 60.0
LONGEST_UNTIL_THE_FIRST_IN_SECONDS = 8.0
LONGEST_WITH_NOTHING_NEW_IN_SECONDS = 4.0     # after one was hit
PAUSE_BETWEEN_LOOKS_IN_SECONDS = 0.002        # only lets the Mac see a stop: a look takes far longer
MOST_LOOKS_MISSED = 3
MOST_DRAWN_ANEW = 0.15               # of what is looked at, from one look to the next: more may be another page

# How the thing that was named looks.
HALF_BOXES_IN_PIXELS = (90, 55, 35)  # around the named point, where it and what is behind it are read; a smaller one
                                     # where the ground is not of one color
NAMED_WITHIN_IN_PIXELS = 20.0        # of the edge of the thing: a planner names a point some points aside
SMALLEST_THING_IN_PIXELS = 4.0
LARGEST_SHARE_OF_THE_BOX = 0.85
LEAST_FILLED = 0.1                   # of its box: less, with something in it, is only a line around that
LEAST_LEVELS_APART = 24              # from what is behind it
LEAST_SHARE_OF_ITS_COLOR = 0.5       # on the way from what is behind it to its color: it may still be fading in
MOST_SHARE_OF_ITS_COLOR = 1.4        # and it may be drawn lighter under the pointer
MOST_LEVELS_ASIDE = 36.0             # from that way
MOST_LEVELS_OF_ONE_COLOR = 60        # between the example of the picture and what is at its point now
SMALLEST_SHARE_OF_ITS_SIZE, LARGEST_SHARE_OF_ITS_SIZE = 0.4, 2.2      # it may grow or shrink
MOST_STRETCHED = 1.6                 # of its width against its height
MOST_FILLED_APART = 0.3              # of its box

# Which one is which from look to look.
SAME_PLACE_IN_PIXELS = 2.0
SAME_PLACE_IN_SIZES = 0.12           # one that was hit and rests: what is drawn further away is another one
SHOTS_KEPT = 4                       # of one thing, for its speed
SPEEDS_KEPT = 10                     # of the last things that were seen twice
LEAST_SPEED_IN_PIXELS = 25.0         # a second: less is what the compression leaves
MOST_AHEAD_IN_SIZES = 0.15           # what goes further than this until the click has to be seen twice before it
SENDING_LAG_IN_SECONDS = 0.012       # from the click that is sent to the one that lands
LONGEST_TO_ANSWER_IN_SECONDS = 0.25  # of a window, to a click: what is there after it was not hit, or stays
TIMES_THE_SLOWEST = 2.0              # of the ones that went away after a click: one that is there for longer is another
MOST_FOLLOWERS = 1                   # at one place with no look that shows it empty: more, and it is one that stays
MOST_THAT_STAY = 3                   # with none that went after a click: they do not answer to clicks

# One surface that takes a color.
HALF_SURFACE_IN_POINTS = 32.0
LEAST_SHARE_OF_THE_SURFACE = 0.55    # the rest is what is written on it
LONGEST_UNTIL_THE_COLOR_IN_SECONDS = 20.0
SECONDS_IT_STAYS = 0.35              # with the color from the first look on: it is not left over from the click before
