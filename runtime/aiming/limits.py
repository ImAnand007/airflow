from __future__ import annotations

LEFT, RIGHT = "left", "right"

PAUSE_BETWEEN_KEYS_IN_SECONDS = 0.02    # about a picture of the drawing: a key that is missed is made up for after the row
LEAST_REST_IN_SECONDS = 0.16         # from the last key, with nothing new in the drawing: it rests
LONGEST_REST_IN_SECONDS = 0.45       # something else may go on around it
LONGEST_AIMING_IN_SECONDS = 8.0
MOST_KEYS_IN_A_ROW = 30
PAUSE_BETWEEN_LOOKS_IN_SECONDS = 0.005
MOST_LOOKS_MISSED = 3

# What turns is learned on its way to the first point: from a few poses that are clearly apart around the named middle.
KEYS_OF_THE_FIRST_ROWS = (5, 10, 15, 15, 15, 15)     # a key may turn it by one degree or by six
FEWEST_POSES = 3
MOST_POSES = 9
POSES_BEFORE_IT_IS_NOT_ROUND = 5      # until then the round thing that is drawn there is what it turns around
WIDE_ENOUGH_IN_DEGREES = 32.0        # from the first pose to the last one, for its tip to be told from what is behind it
APART_IN_DEGREES = 18.0              # two poses closer than this hide the same part of what is behind the tip
MOST_UNEVEN = 2.5                    # a key turns it by up to this many times more than another one
ROWS_WITH_NOTHING = 2                # with nothing that changed anywhere: these keys do not get there, or it is at its end

# The pointer: what goes on from the hub outward.
LARGEST_REACH_IN_PIXELS = 160
HUB_IN_PIXELS = 6.0                  # around a middle where nothing round is drawn
EDGE_OF_A_HUB_IN_PIXELS = 2.0        # past the outline of something round
SHORTEST_POINTER_IN_PIXELS = 6.0
WIDEST_GAP_IN_PIXELS = 4             # where what is behind it has its color
SHARE_OF_THE_TIP = 0.85              # of the way out, from where on it is the tip
LARGEST_SPREAD_IN_PIXELS = 4.0       # of how far the tips are from their middle: more, and they are not of one thing
LEAST_LEVELS_APART = 30
NAMED_WITHIN_IN_PIXELS = 4.0         # how exactly a planner names the point that it turns around
ROUND_WITHIN_IN_PIXELS = 0.8         # and the middle of something round that is drawn there
SEEN_WITHIN_IN_PIXELS = 0.4          # and how exactly the tip is seen

CLOSE_ENOUGH_IN_DEGREES = 0.6
SHARE_OF_A_STEP = 0.55               # nearer to the point than this no key is sure to bring it
LEAST_CHANGED_BY_A_TURN = 0.01       # of the drawing around it
STANDS_STILL_IN_DEGREES = 0.4        # after a row of keys: it turns no further that way

# Round things, as what is let go often is.
SMALLEST_RADIUS_IN_PIXELS, LARGEST_RADIUS_IN_PIXELS = 5.0, 24.0
MIDDLE_WITHIN_IN_PIXELS = 7.0        # of the point that was named, for something round to be what turns there
LEAST_EDGE_LEVELS = 25.0
LEAST_ROUND = 0.75                   # of the outline that shows an edge
LEAST_ROUND_IN_THE_MIDDLE = 0.85
LEAST_COLOR = 0.25                   # how far from gray, as a share of its strongest level
MOST_COLORS_APART = 0.33
MOST_DISCS = 90

# Where something round that is let go comes to lie.
LEAST_DISCS = 3
LEAST_WALL_LEVELS = 30.0
LEAST_SHARE_OF_A_LINE = 0.7          # of its length that shows an edge: a wall beside them, or the line they hang from
RADII_OF_THINGS_IN_PIXELS = tuple(size / 2 for size in range(12, 41))
FURTHEST_WAY_IN_DEGREES = 80.0
WAY_STEP_IN_DEGREES = 1.0
NARROWEST_WAY_IN_DEGREES = 3.0       # a key turns it by about as much
HITS_WITHIN_IN_RADII = 1.7           # it slips past what it only grazes
TOUCHES_WITHIN_IN_RADII = 2.3
MOST_SHOTS_TOLD = 3
MOST_SHOTS_TRIED = 8                 # each with the best one after it
LONGEST_WAY_IN_SECONDS = 1.6         # of what was let go, until it lies
PAUSE_BETWEEN_FIELDS_IN_SECONDS = 0.08
SECONDS_TO_GO = 0.35                 # from the key that lets it go: later it went by itself, or for something else
LONGEST_HIDDEN_IN_SECONDS = 0.7      # behind a message that is shown over the drawing now and then
