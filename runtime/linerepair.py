from __future__ import annotations

import re
from dataclasses import dataclass

MOST_LINES = 60
QUOTE = re.compile(r'(?<!\\)"')
OPENS_A_TEXT = re.compile(r'^\s*(?:type|select_text|note|answer)\b[^"]*"')
# The list and the history name the control of each number, and a model may copy that name after it, or the
# x and y of the instructions. The number is what counts.
NAMED_AFTER = re.compile(r'^(\s*(?:press|open|menu|focus)\s+#\d+(?:\s+\d+\s+\d+)?)'
                         r'\s+(?:\([a-z]+ ".*"\)|(?:[a-z]+\s+)?"(?:[^"\\]|\\.)*"|x y)\s*$')

# An action line with a bare tag before it, after it or both, as a model used to calling tools may wrap one or several.
BARE_TAG = r"(invoke|action|command|line)>"
AT_A_TAG = re.compile(rf"\s*+(?:<{BARE_TAG})?+\s*+([a-z][^<>\n]*+)?+(?:</{BARE_TAG})?+\s*+")


@dataclass(frozen=True)
class TaggedLine:
    opens: str | None
    line: str
    closes: str | None


def tagged_line(line: str) -> TaggedLine | None:
    """The bare tags at the ends of a line and what is between them, or None when the line is anything else."""
    found = AT_A_TAG.fullmatch(line)
    if found is None or not (found[1] or found[3]):
        return None

    return TaggedLine(found[1], (found[2] or "").rstrip(), found[3])


class LineRepair:
    def __init__(self) -> None:
        self._held: list[str] = []

    def whole(self, line: str) -> str | None:
        """The line as it should be read, or None while a quoted text it opened goes on in the next lines."""
        if not self._held and (tagged := tagged_line(line)) is not None:
            line = tagged.line
        if self._held or (OPENS_A_TEXT.match(line) and _is_open(line)):
            self._held.append(line)
            joined = "\\n".join(self._held)
            if _is_open(joined) or not line.rstrip().endswith('"'):
                return None
            self._held.clear()
            return joined

        return NAMED_AFTER.sub(r"\1", line)

    def left_open(self, at_end: bool = False) -> list[str]:
        """The lines held for a text that never closed, given back to be read one by one."""
        if not at_end and len(self._held) < MOST_LINES:
            return []
        held, self._held = self._held, []

        return held


def _is_open(line: str) -> bool:
    return len(QUOTE.findall(line)) % 2 == 1
