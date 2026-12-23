from __future__ import annotations

POINTS_A_PIXEL = 2.0                 # of a look: a thin wall still shows, and a look is ready in a few milliseconds
LEAST_LEVELS_APART = 24              # from the ground, in any color

LONGEST_SEARCH_IN_SECONDS = 2.5      # for something that moves by itself
LONGEST_LEG_IN_SECONDS = 20.0        # to one point
LONGEST_CLOSED_IN_SECONDS = 3.0      # with no free way to the point
LONGEST_KEPT_IN_SECONDS = 6.0        # on its own after the last point, while the next line is planned
LONGEST_UNSEEN_IN_SECONDS = 0.4      # and it is looked for again
WINDOW_ASKED_EVERY_IN_SECONDS = 0.3
LONGEST_ASKING_IN_SECONDS = 0.5
LONGEST_WITH_NO_ANSWER_IN_SECONDS = 2.0      # and it is taken for another window
STOP_ASKED_EVERY_IN_SECONDS = 0.05   # while something is waited for
LONGEST_LETTING_GO_IN_SECONDS = 2.5  # of what was kept, when the next line comes
LONGEST_AHEAD_IN_SECONDS = 0.2       # a key due sooner is waited for with no other look, which may take too long
LATEST_KEY_IN_WIDTHS = 0.5           # a key later than this turns it somewhere else: the way is planned again
MOST_LOOKS_MISSED = 3
PAUSE_BETWEEN_LOOKS_IN_SECONDS = 0.005
PAUSE_WHEN_KEEPING_IN_SECONDS = 0.03  # leaves the Mac to the picture of the next turn
SECONDS_A_LOOK = 0.05                # until one was timed here

FIRST_LAG_IN_SECONDS = 0.08          # from a key to the turn as it is seen, until one was timed here
LONGEST_LAG_IN_SECONDS = 0.4
SHARE_OF_A_NEW_LAG = 0.3
LONGEST_ANSWER_IN_SECONDS = 0.25     # to a key, over the lag and two steps
MOST_KEYS_UNANSWERED = 4

SHORTEST_STOP_IN_SECONDS = 0.45      # with nothing new at its front, it has stopped
RESTS_OF_A_STOP = 3.0                # and this many of its longest rests between two steps
