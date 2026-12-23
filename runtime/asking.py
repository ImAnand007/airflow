from __future__ import annotations

import re

from . import quoted
from .lang import document, fold, load

ASK_INTENT = "ask"
WORDS_BEFORE_A_QUESTION = 1                  # "a qué hora", "hey what's the time"

_WORD = re.compile(r"[\w']+")


def wants_words(transcript: str, lang: str) -> bool:
    """Whether a request is only complete once something is said back: it asks to be told, or it is a question."""
    return asks_to_be_told(transcript, lang) or opens_with_a_question(transcript, lang)


def asks_to_be_told(transcript: str, lang: str) -> bool:
    """Whether the request asks for something to be said back, outside any dictated text."""
    said = " ".join(fold(_without_quotations(transcript)).split())
    if not said:
        return False

    return any(_says(said, fold(phrase)) for phrase in _ask_phrases(lang))


def _without_quotations(transcript: str) -> str:
    """The request with every quoted span blanked, so dictated words are never read as intent."""
    spans = quoted.find_spans(transcript)
    if not spans:
        return transcript

    characters = list(transcript)
    for start, end in spans:
        characters[start:end] = " " * (end - start)

    return "".join(characters)


def _ask_phrases(lang: str) -> tuple[str, ...]:
    """The language's ask phrases, or its task markers when it lists none (data/lang/<code>.yaml)."""
    try:
        fast = load(lang).fast
    except (KeyError, OSError, ValueError):
        return ()
    if not isinstance(fast, dict):
        return ()
    verbs = fast.get("verbs")
    listed = verbs.get(ASK_INTENT) if isinstance(verbs, dict) else None
    if not isinstance(listed, list) or not listed:
        listed = fast.get("task_markers")
    if not isinstance(listed, list):
        return ()

    return tuple(str(phrase) for phrase in listed)


def _says(said: str, phrase: str) -> bool:
    """Whether the folded request contains the folded phrase as whole words."""
    phrase = phrase.strip()
    if not phrase:
        return False

    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", said) is not None


def opens_with_a_question(text: str, lang: str) -> bool:
    """Whether a text starts as a question. An accent tells a question word of Spanish from a joining one."""
    words = _WORD.findall(text.casefold().replace("’", "'"))
    openings = [str(phrase).split() for phrase in document(lang).get("question_openings") or ()]

    return any(words[start:start + len(opening)] == opening
               for opening in openings for start in range(WORDS_BEFORE_A_QUESTION + 1))
