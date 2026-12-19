# The pointer is looked at from a little before a pointing word to a little after it: a hand often
# reaches its target just after "this" is said, rarely long before. With times the speech model
# measured, the span is tight; with times estimated from the length of the words, wider.
EXACT_LEAD_IN_SECONDS = 0.15
EXACT_LAG_IN_SECONDS = 0.4
APPROXIMATE_LEAD_IN_SECONDS = 0.4
APPROXIMATE_LAG_IN_SECONDS = 0.6

# Time on an element while the word is said counts in full; time just before or after it counts at
# this weight, so a hand that was on a button for the whole of a short "here" and then moved straight
# on to the next one still means the first (data/eval/deixis.yaml: *-pointer-leaves-right-after-the-word).
MARGIN_WEIGHT = 0.5

# A pointer that only crosses an element on its way somewhere else does not point at it: it has to
# stay on it at least this long (weighted as above).
MINIMUM_DWELL_IN_SECONDS = 0.08

# A label read back to the user ("what is this?") is cut at this length.
NAME_LIMIT_IN_CHARACTERS = 120

# The keys that move what is selected in a list to the Trash; the gate asks before they are sent.
DELETE_KEY_COMBINATION = "cmd+backspace"

# Kinds of element that are items of a list (a file, a message): the only ones "delete this" acts on.
LIST_ITEM_KINDS = ("row", "cell")

# How many elements up from the one accessibility finds on top of a point are looked at to tell
# whether it is inside the element pointed at (or that element inside it).
ANCESTORS_CHECKED = 12
