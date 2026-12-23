from __future__ import annotations

# The space things come down in, and its cells, in pixels of a look (two points each).
FEWEST_COLUMNS = 4
MOST_COLUMNS = 40
FEWEST_ROWS = 6
SMALLEST_CELL_IN_PIXELS = 5.0
LEAST_OPEN_SHARE = 0.03              # of a line across the space: less is its side, as a full row has some gap
LEAST_SHARE_ON_THE_GRID = 0.9        # of the edges that are drawn
MOST_CHANGES_TRIED = 5
MOST_SHARE_CHANGED = 0.5             # of the window, between two looks
LOOKS_FOR_A_GRID = 4
LOOKS_BEFORE_READ_ANEW = 5           # in a row that fit no pile that was expected: a row that goes takes some
LOOKS_KEPT_UNREAD = 8

# What comes down.
MOST_CELLS = 8
LARGEST_SHIFT_IN_CELLS = 0.2         # aside of a column: more, and it is on its way to the next one

# The keys that move it, as nearly every surface of this kind has them.
LEFT, RIGHT, DOWN, TURN, LET_GO = "left", "right", "down", "up", "space"

FIRST_LAG_IN_SECONDS = 0.08          # from a key to what it does, until one was timed here
SHARE_OF_A_NEW_LAG = 0.3
LAGS_OF_AN_ANSWER = 2.5              # a key that did nothing in this many lags, and some looks, did nothing
LEAST_ANSWER_IN_SECONDS = 0.16
LONGEST_HIDDEN_IN_SECONDS = 1.0      # partly over the top after a turn
MOST_ROWS_HIDDEN = 3                 # or as long as it takes to come down this far
LONGEST_LANDING_IN_SECONDS = 0.45    # from the key that lets go: later, the key does not let go here
LONGEST_FIND_IN_SECONDS = 2.5
LONGEST_BETWEEN_TWO_IN_SECONDS = 2.5   # from one that lands to the next one, with what is drawn when a row goes
SECONDS_TO_PLACE, LAGS_TO_PLACE = 0.35, 5.0
LONGEST_KEPT_IN_SECONDS = 10.0       # with no new line; the end of a request ends it too
LONGEST_LETTING_GO_IN_SECONDS = 5.0  # of what was kept when the next line comes, with one on its way down
PAUSE_WHEN_KEEPING_IN_SECONDS = 0.06    # leaves the Mac to the picture of the next turn
MOST_TRIES = 6
MOST_TRIES_WITH_NO_ANSWER = 2
MOST_LOOKS_MISSED = 3
MOST_LOOKS_UNLIKE = 8                # that show something else move: this is another kind of window
PAUSE_BETWEEN_LOOKS_IN_SECONDS = 0.004
PAUSE_BETWEEN_FIRST_LOOKS_IN_SECONDS = 0.03

FIRST_ROWS_A_SECOND = 4.0            # that it comes down by itself, until it was timed here
LEAST_ROWS_TIMED = 2
SHARE_OF_A_NEW_SPEED = 0.4

# What is told to the planner.
MOST_PLACES_TOLD = 5
MOST_PLACES_TRIED = 12               # of the first one, each with the best of the second
LONGEST_LOOK_FOR_A_TURN_IN_SECONDS = 0.6   # for the note of a turn, with the space known from before
LONGEST_FIRST_LOOK_IN_SECONDS = 1.6        # to find the space
MOST_KEPT_A_TURN = 1                 # that would land before an answer and are placed with none, when a turn begins
FIRST_OPENING_IN_SECONDS = 2.0       # from a line that ended to the note of the next turn, until one was timed
FIRST_ANSWER_IN_SECONDS = 1.2        # and from the note to the line
SHARE_OF_A_NEW_TIME = 0.5
MOST_FIRST_LOOKS = 2                 # turns of a request that search for one where none was found
ROWS_TO_BEGIN = 2                    # it comes down while its place is worked out and its first keys go out
SPARE_ROWS = 2                       # lower than it should be when the line runs
