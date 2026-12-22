from __future__ import annotations

SEPARATOR = " | "
CUT = "…"
MOST_CHARACTERS = 60            # of the words of one item
FEWEST_CHARACTERS = 24          # of one item in a long list, or out of view
ALL_CHARACTERS = 2400           # of the items of one read
MOST_TEXTS = 12                 # a container with more than these is a part of the page and not one item
TELLING_LETTERS = 3             # fewer are the initials of a picture, a mark or a unit
SHORTEST_CUT = 12               # characters of a text that are still worth showing
MOST_OF_THEM = 2 / 3            # a control that this part of the items has is of the list, and not a name of one
MOST_UNNAMED = 12               # controls without a name listed for one page
UNNAMED_SIDES = (8.0, 120.0)    # points: smaller is a hair of the layout, larger a layer over other things
