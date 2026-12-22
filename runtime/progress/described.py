from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from ..lang import document
from ..quoted import find_spans
from .controls import normalize
from .goals import Goal, parse_goal

type Terms = Mapping[str, Sequence[str]]


def visible_goal(transcript: str, lang: str) -> Goal | None:
    """The goal that the screen can be checked for, or None when the request only describes what has to come about.

    "Until you see Orion" names a text to look for, and "until there is a winner" does not.
    """
    goal = parse_goal(transcript, lang)
    if goal is None or not goal.is_text:
        return goal

    terms = document(lang).get("described_goals")
    words = transcript.split()
    start = _start_of(goal.target.split(), [normalize(word) for word in words])
    if not terms or start is None:
        return goal

    condition = " ".join(map(normalize, words[:start]))
    text = _named_text(condition, words[start:start + len(goal.target.split())], terms)

    return replace(goal, target=normalize(text)) if text else None


def _start_of(target: list[str], words: list[str]) -> int | None:
    """Where the target was last said, comparing its words without the punctuation around each."""
    wanted = [normalize(word) for word in target]
    starts = range(len(words) - len(wanted), -1, -1)

    return next((start for start in starts if words[start:start + len(wanted)] == wanted), None)


def _named_text(condition: str, said: list[str], terms: Terms) -> str | None:
    """The text these words name after the condition, or None when they describe something."""
    folded = [normalize(word) for word in said]
    text = " ".join(said)
    if _is_name(text):
        return text
    if folded[0] in terms["articles"] and folded[1:2] and folded[1] in terms["text_nouns"]:
        named = " ".join(said[2:])
        if _is_name(named):
            return named

    if (reported := _reported(said, folded, terms)) is not None:
        return None if normalize(reported).split()[0] in terms["reports"] else reported
    if condition.endswith(tuple(terms["says"])):
        return None if folded[0] in terms["reports"] else text

    is_description = condition.endswith(tuple(terms["exists"])) or folded[0] in terms["openings"]
    return None if is_description else text


def _is_name(text: str) -> bool:
    """Whether a text is quoted, starts with a capital letter or has no letters at all."""
    if any(start == 0 and end >= len(text.rstrip(" .,;!?")) for start, end in find_spans(text)):
        return True

    first_letter = next((character for character in text if character.isalpha()), "")
    return bool(text) and (not first_letter or first_letter.isupper())


def _reported(said: list[str], folded: list[str], terms: Terms) -> str | None:
    """What follows "that says", in "a sign that says ready"."""
    for place in range(1, len(said)):
        if " ".join(folded[:place]).endswith(tuple(f" {phrase}" for phrase in terms["that_says"])):
            return " ".join(said[place:])

    return None
