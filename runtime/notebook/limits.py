from ..pagetext import MAX_CHARS

MAX_READS = 6
MOST_PLACES = 3                  # texts kept without being asked for, of the places the task last came back to
PLACE_CHARS = 4000
OLDER_READ_CHARS = 2000
OLDER_READ_TAIL_CHARS = 50
OMISSION_MARKER = "\n[... {omitted} characters omitted ...]\n"
TITLE_AND_ENVELOPE_CHARS = 1200
LATEST_READ_CHARS = MAX_CHARS
MAX_TOTAL_CHARS = 2 * MAX_CHARS
LATEST_ESCAPED_CHARS = MAX_TOTAL_CHARS - TITLE_AND_ENVELOPE_CHARS
