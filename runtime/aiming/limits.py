from __future__ import annotations

LEFT, RIGHT = "left", "right"

PAUSE_BETWEEN_KEYS_IN_SECONDS = 0.035   # a surface that asks for its keys at every picture misses a shorter one
LEAST_REST_IN_SECONDS = 0.16         # from the last key, with nothing new in the drawing: it rests
LONGEST_REST_IN_SECONDS = 1.0
LONGEST_AIMING_IN_SECONDS = 8.0
MOST_KEYS_IN_A_ROW = 30
PAUSE_BETWEEN_LOOKS_IN_SECONDS = 0.005
MOST_LOOKS_MISSED = 3

# What turns is learned on its way to the first point: from a few poses that are clearly apart around the named middle.
KEYS_OF_A_FIRST_ROW = 5
FEWEST_POSES = 3
MOST_POSES = 9
MOST_FIRST_ROWS = 9
WIDE_ENOUGH_IN_DEGREES = 36.0        # from the first pose to the last one, for its tip to be told from what is behind it
MOST_ROWS_WITH_NOTHING = 2           # before the other key is tried, and before nothing is said to turn

# The tip: the far end of what changes around the point.
LARGEST_REACH_IN_PIXELS = 160
SMALLEST_REACH_IN_PIXELS = 8
RING_IN_PIXELS = 2
LEAST_CHANGED_OF_A_RING = 0.02
WIDEST_GAP_IN_PIXELS = 8
SHARE_OF_THE_TIP = 0.85              # of the way out, from where on it is the tip
LEAST_TIP_IN_PIXELS = 3
LEAST_LEVELS_APART = 30
NAMED_WITHIN_IN_PIXELS = 4.0         # how exactly a planner names the point that it turns around
ROUND_WITHIN_IN_PIXELS = 0.8         # and the middle of something round that is drawn there
SEEN_WITHIN_IN_PIXELS = 0.4          # and how exactly the tip is seen

CLOSE_ENOUGH_IN_DEGREES = 0.6
SHARE_OF_A_STEP = 0.55               # nearer to the point than this no key is sure to bring it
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
LEAST_SHARE_OF_A_WALL = 0.7          # of the way from the highest of them to where it is let go
FURTHEST_WAY_IN_DEGREES = 80.0
WAY_STEP_IN_DEGREES = 1.0
NARROWEST_WAY_IN_DEGREES = 3.0       # a key turns it by about as much
HITS_WITHIN_IN_RADII = 1.8           # it slips past what it only grazes
TOUCHES_WITHIN_IN_RADII = 2.45
MOST_SHOTS_TOLD = 4
LONGEST_WAY_IN_SECONDS = 1.6         # of what was let go, until it lies
PAUSE_BETWEEN_FIELDS_IN_SECONDS = 0.08
