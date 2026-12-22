from __future__ import annotations

SECONDS_BETWEEN_READS = 0.15         # from the start of one read to the start of the next one
STEP_IN_SECONDS = 0.05               # how often the pause between two reads looks at the stop
READS_THAT_CONFIRM = 2               # of other news, whose words may still be arriving, and of words that went
SECONDS_GONE = 1.0                   # a read of a page that draws itself again misses texts for a moment
MOST_READS_TO_SETTLE = 5             # after a line of the same reply, before its wait begins
LONGEST_IN_SECONDS = 16.0            # when the task says nothing about it
LEAST_STEM_LETTERS = 3
MOST_TEXTS_TOLD = 3
MOST_CHARACTERS_TOLD = 160
MOST_LINES_KEPT = 12                 # of those under a wait, told as not run
