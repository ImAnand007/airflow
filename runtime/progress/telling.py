from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from ..quoting import quote_field
from ..relevance.tokens import is_said, words

MOST_FACTS = 4
FEW_TEXTS = 3               # a note or a message that opens says little, and all of it is what was opened
FACT_CHARACTERS = 90
FEWEST_LETTERS = 3          # fewer are the initials of a picture, a mark or a unit


def find_facts(texts: Sequence[str], request: tuple[str, ...]) -> list[str]:
    """What of the new texts of a place says something about the request, each name with what follows it.

    Args:
        texts: The texts that no place before showed, in reading order.
        request: The words of the request that say something.
    """
    if len(texts) <= FEW_TEXTS:
        return [_quoted(text) for text in texts if sum(map(str.isalpha, text)) >= FEWEST_LETTERS]

    said = [{word for word in words(text) if is_said(word, request)} for text in texts]
    common = Counter(word for spoken in said for word in spoken)
    ranked = sorted((place for place, spoken in enumerate(said) if spoken),
                    key=lambda place: -sum(1 / common[word] for word in said[place]))

    chosen = sorted(ranked[:MOST_FACTS])

    return [_with_what_follows(texts, place, said) for place in chosen]


def _with_what_follows(texts: Sequence[str], place: int, said: Sequence[set[str]]) -> str:
    """A text and its value: the next one, unless the request names it too."""
    pair = texts[place:place + 2] if _pairs(place, said) else texts[place:place + 1]

    return " ".join(_quoted(text) for text in pair)


def _pairs(place: int, said: Sequence[set[str]]) -> bool:
    return place + 1 < len(said) and not said[place + 1]


def _quoted(text: str) -> str:
    return f'"{quote_field(text, FACT_CHARACTERS)}"'
