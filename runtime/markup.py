from __future__ import annotations

import re

_KEYWORD = (
    r"(?:dsml|antml|tool[▁_ -]?call(?:s)?|tool[▁_ -]?use|"
    r"function[▁_ -]?call(?:s)?|function\s*=|invoke\b|parameter\b)"
)
WRAPPER_START = re.compile(rf"(?i)^[\s{{\[(\"'<＜|｜/]*?{_KEYWORD}")
WRAPPER_LEADING = frozenset("{[(\"'<＜|｜/")
TAG_NEXT = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_!?|｜/<＜")
ESCAPE_KEYWORDS = ("lt", "#60", "#x3c")
WRAPPER_CANDIDATE_LIMIT = 32
