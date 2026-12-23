from __future__ import annotations

import re

from . import quoted
from .lang import document, fold, load

ASK_INTENT = "ask"
CLOSE_WORDS = "close"
PAUSES = ",;:.!?"
INTENTS_SHOWN_ON_SCREEN = ("open", "search", "play")
WORDS_BEFORE_A_QUESTION = 1                  # "a qué hora", "hey what's the time"

_WORD = re.compile(r"[\w']+")


def wants_words(transcript: str, lang: str) -> bool:
    """Whether a request is only complete once something is said back: it asks to be told, or it is a question."""
    if asks_to_be_told(transcript, lang):
        return True

    return opens_with_a_question(transcript, lang) and not _begins_with_what_shows_it(transcript, lang)


def asks_only_to_close(transcript: str, lang: str) -> bool:
    """Whether all that a request asks for is to close something: it is done once that is gone."""
    first = next(iter(_WORD.findall(fold(transcript))), "")
    commands = document(lang).get("commands") or {}
    closing = [fold(word) for lists in ("words", "verbs") for word in _texts((commands.get(lists) or {}).get(CLOSE_WORDS))]
    endings = ("", *map(fold, _texts(commands.get("clitics"))))

    return any(first == word + ending for word in closing for ending in endings) and last_part(transcript, lang) == transcript


def last_part(transcript: str, lang: str) -> str:
    """The words after the last joining word or pause, where the last instruction of a request may be."""
    joins = {fold(str(phrase)) for phrase in document(lang)["fast"]["conjunctions"]}
    words = transcript.split()
    starts = [place for place in range(1, len(words))
              if words[place - 1][-1] in PAUSES or fold(words[place - 1]) in joins]

    return " ".join(words[max(starts, default=0):])


def asks_to_be_told(transcript: str, lang: str) -> bool:
    """Whether the request asks for something to be said back, outside any dictated text."""
    said = " ".join(fold(_without_quotations(transcript)).split())
    if not said:
        return False

    return any(_says(said, fold(phrase)) for phrase in _ask_phrases(lang))


def _begins_with_what_shows_it(transcript: str, lang: str) -> bool:
    """Whether the first word opens, searches or plays: the question after it is what to look for."""
    first = next(iter(_WORD.findall(fold(transcript))), "")

    return any(first == fold(phrase) for intent in INTENTS_SHOWN_ON_SCREEN for phrase in _phrases_of(intent, lang))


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
    return _phrases_of(ASK_INTENT, lang) or _texts(_fast_words(lang).get("task_markers"))


def _phrases_of(intent: str, lang: str) -> tuple[str, ...]:
    verbs = _fast_words(lang).get("verbs")

    return _texts(verbs.get(intent)) if isinstance(verbs, dict) else ()


def _fast_words(lang: str) -> dict:
    try:
        fast = load(lang).fast
    except (KeyError, OSError, ValueError):
        return {}

    return fast if isinstance(fast, dict) else {}


def _texts(listed: object) -> tuple[str, ...]:
    return tuple(str(phrase) for phrase in listed) if isinstance(listed, list) else ()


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
