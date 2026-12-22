from __future__ import annotations

import re
from collections.abc import Iterable

SAME_WORDS_SHARE = 0.5     # the same outcome told again in 9 answers of a task shared from 0.54 to 1 of its words

TIMES_SENT_BACK = 2     # the parts of a task are told alike: the second one is still checked

_WORD = re.compile(r"[^\W\d_]+")
_FIGURE = re.compile(r"\d+(?:[.,:]\d+)*")


def says_again(answer: str, earlier_answers: Iterable[str]) -> bool:
    """Whether an answer tells an outcome already told so many times: mostly its words, and all of its figures."""
    return sum(_says_the_same(answer, earlier) for earlier in earlier_answers) >= TIMES_SENT_BACK


def _says_the_same(one: str, other: str) -> bool:
    words, other_words = (set(_WORD.findall(answer.casefold())) for answer in (one, other))
    if not words or set(_FIGURE.findall(one)) != set(_FIGURE.findall(other)):
        return False

    return len(words & other_words) >= SAME_WORDS_SHARE * len(words | other_words)
