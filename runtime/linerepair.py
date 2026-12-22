from __future__ import annotations

import re

MOST_LINES = 60
QUOTE = re.compile(r'(?<!\\)"')
OPENS_A_TEXT = re.compile(r'^\s*(?:type|select_text|note|answer)\b[^"]*"')
# The history names the control of each step, and a model may copy that name after its number.
NAMED_AFTER = re.compile(r'^(\s*(?:press|open|menu|focus)\s+#\d+(?:\s+\d+\s+\d+)?)\s+\([a-z]+ ".*"\)\s*$')


class LineRepair:
    def __init__(self) -> None:
        self._held: list[str] = []

    def whole(self, line: str) -> str | None:
        """The line as it should be read, or None while a quoted text it opened goes on in the next lines."""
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
