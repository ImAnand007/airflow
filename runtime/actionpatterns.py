from __future__ import annotations

import re

from .actionwords import COLORS

# The shapes a mark is drawn with; a client draws one it does not know as a box.
DRAW_SHAPES = ("circle", "box", "underline", "highlight", "arrow", "text")
MAX_NUMBER_DIGITS = 12

NUMBER = re.compile(r"(?P<sign>[+-]?)(?P<digits>[0-9]+)")
# How long a line waits before the next one of its reply: `wait 0.8`.
SECONDS = re.compile(r"(?P<seconds>[0-9]{0,3}(?:\.[0-9]{1,3})?)\s?s?")
MOST_TIMES = 99
# How many times a key or a scroll is done: `key down x5`.
TIMES = re.compile(r"^(?P<what>\S.*?)\s+[x×]\s?(?P<times>[0-9]+)$")
LINE = re.compile(
    rf"""^\s*(?P<verb>[a-z_]+)
        (?:\s+(?P<shape>{"|".join(DRAW_SHAPES)}))?
        (?:\s+\#(?P<target>\d+))?
        (?:\s+"(?P<text>(?:[^"\\]|\\.)*)")?
        (?:\s+(?P<bare>[^\s"#][^"#]*?))?
        \s*$""",
    re.X,
)

# `drag` has its own shape because every form is exact and a malformed drag must be rejected,
# never half-read: `drag #A #B`, `drag #A dx dy` or `drag #A x1 y1 x2 y2`.
DRAG = re.compile(
    r"""^\s*(?P<verb>drag)
        \s+\#(?P<target>\d+)
        (?:
            \s+\#(?P<target2>\d+)
          | \s+(?P<x1>\d+)\s+(?P<y1>\d+)\s+(?P<x2>\d+)\s+(?P<y2>\d+)
          | \s+(?P<dx>[+-]?\d+)\s+(?P<dy>[+-]?\d+)
        )
        \s*$""",
    re.X,
)

# A point of an element: a click on it, a mark at it, or a wait until what is drawn there changes.
POINT = re.compile(rf'^(?:(?P<verb>press|open|menu|wait)|draw\s+(?P<shape>{"|".join(DRAW_SHAPES)}))'
                    r'\s+\#(?P<target>\d+)\s+(?P<x>\d+)\s+(?P<y>\d+)(?:\s+"(?P<label>(?:[^"\\]|\\.)*)")?$')

# A part of the window to see larger in the next picture: an element, what is around a point of it, or between two corners.
CLOSER = re.compile(r"^look\s+#(?P<target>\d+)(?:[\s,]+(?P<x1>\d+)[\s,]+(?P<y1>\d+)(?:[\s,]+(?P<x2>\d+)[\s,]+(?P<y2>\d+))?)?$")

# The places of an element that what moves by itself in it is taken to, in their order: `steer #3 350 729 512 400`.
# And where what comes down in it is let go, each an x and some quarter turns: `place #3 452 1 610 0`.
# Or the point that something turns around and the one it is aimed at: `aim #3 659 757 720 250`.
# Or an example of what to click as it comes, or one surface with the color it has to turn, and how many times:
# `hit #3 350 729`, `hit #3 350 729 0 100 900 700 times 20` in a box, `hit #3 350 729 green times 5`.
PAIRS = re.compile(r"^(?P<verb>steer|place|aim(?=\s+#\d+(?:[\s,;]+\d+[\s,]+\d+){2}\s*$)"
                   r"|(?P<hits>hit)(?=\s+#\d+(?:(?:[\s,;]+\d+[\s,]+\d+){2})?[\s,;]+\d+[\s,]+\d+(?:\s+[a-z]|\s*$)))"
                   r"\s+#(?P<target>\d+)(?P<points>(?:[\s,;]+\d+[\s,]+\d+)+)"
                   rf"(?(hits)(?:\s+(?P<how>(?:{'|'.join(COLORS)})(?:\s+times\s+\d{{1,3}})?|times\s+\d{{1,3}}))?)\s*$")

# A control by its kind and label instead of an id of the current screen (`press button "Save"`): it is
# found when the line runs, so it may be on a screen that is not open yet (runtime/world/).
NAMED = re.compile(r"""^(?:(?P<verb>press|open|menu|focus|type|paste)|key\s+(?P<combo>\S+)\s+on)
        \s+(?P<kind>[a-z]+)\s+"(?P<label>(?:[^"\\]|\\.)*)"
        (?:\s+"(?P<text>(?:[^"\\]|\\.)*)")?\s*$""", re.X)
# The lines that stand for several steps: a skill with its values, or the last item of the task with other values. And a
# wait for words of the screen, which holds the lines under it: `wait words "parcel" "delivered"`.
PROGRAM = re.compile(r'^(run|again|wait\s+(?:words|gone|enabled)|wait(?=\s+"(?:[^"\\]|\\.)*"\s+"))((?:\s+"(?:[^"\\]|\\.)*")+)\s*$')
# Work on a file or a folder by its path, with no window: `rename "~/Downloads/a.pdf" "b.pdf"`.
FILES = re.compile(r'^(rename|move_file|copy_file|make_folder|trash|list_folder)((?:\s+"(?:[^"\\]|\\.)*")+)\s*$')
QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')
