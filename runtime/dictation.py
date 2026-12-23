from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from . import lang as L, quoted
from .appswitch import width_after_courtesy
from .pack import _Pack
from .phrases import PhraseIndex
from .playback import TOKEN, ends
from .recall.references import has_marker

SEND = "key enter"
_EDGES = " .,;:"
_FIRST_WORDS = 3        # where a request to compose names what it wants: "un mail", "algo lindo", "python code"


@dataclass(frozen=True)
class DictationWords:
    type_verbs: PhraseIndex             # after them comes the text itself
    write_verbs: PhraseIndex            # ... or a request to make one up
    openings: PhraseIndex               # how what is said to somebody begins
    send_endings: PhraseIndex           # "and send it", which ends the text
    enter_endings: PhraseIndex          # "and press enter", wherever that does something
    composed: frozenset[str]            # what is made up: a mail, a poem
    fields: frozenset[str]              # where a text can go
    determiners: frozenset[str]         # and the particles that begin no text ("type of thing")


@lru_cache(maxsize=None)
def dictation_words(code: str) -> DictationWords:
    """The words of dictation in one language, read once."""
    fast = L.load(code).fast or {}
    block = fast.get("dictation") or {}
    endings = {key: [f"{joint} {said}" for joint in fast.get("conjunctions") or () for said in block.get(key) or ()]
               for key in ("send", "enter")}

    return DictationWords(*(_phrases(block.get(key)) for key in ("type", "write", "openings")),
                          _phrases(endings["send"]), _phrases(endings["enter"]),
                          *(frozenset(L.fold(str(word)) for word in entries or ())
                            for entries in (block.get("composed"), block.get("fields"),
                                            [*(fast.get("determiners") or ()), *(fast.get("articles") or ())])))


def _phrases(entries: list[str] | None) -> PhraseIndex:
    said = {tuple(L.fold(str(entry)).split()) for entry in entries or ()}

    return PhraseIndex(sorted((phrase for phrase in said if phrase), key=len, reverse=True))


def written(pack: _Pack, text: str, clauses: int = 1) -> tuple[str, ...]:
    """The lines that write down what was dictated, and send it when that is asked too, or none.

    "Escribí hola, ¿cómo andás?" is a text said letter by letter; "escribí un mail a Juan" asks for one to be made up,
    and a model does that. When it cannot be told apart, the text is for a named field or more is asked after it,
    nothing is written.
    """
    known = dictation_words(pack.code)
    tokens = list(TOKEN.finditer(text))
    folded = [L.fold(token.group(0)) for token in tokens]
    literal = width_after_courtesy(pack, folded, known.type_verbs)
    start = literal or width_after_courtesy(pack, folded, known.write_verbs)
    sent = ends(folded, known.send_endings) or ends(folded, known.enter_endings)
    if not start or has_marker(text) or clauses > (2 if sent else 1):
        return ()

    said = folded[start:len(folded) - sent]
    if not said or not _is_a_text(known, said, is_literal=bool(literal)):
        return ()

    whole = text[tokens[start].start():tokens[len(folded) - sent - 1].end()] if sent else text[tokens[start].start():]
    line = f'type "{_unquoted(whole)}"'

    return (line, SEND) if sent else (line,)


def is_sent(pack: _Pack, text: str) -> bool:
    """Whether what was dictated has to be sent, and not only followed by Enter."""
    folded = [L.fold(token.group(0)) for token in TOKEN.finditer(text)]

    return bool(ends(folded, dictation_words(pack.code).send_endings))


def _is_a_text(known: DictationWords, said: list[str], is_literal: bool) -> bool:
    if known.fields.intersection(said) or known.composed.intersection(said[:_FIRST_WORDS]):
        return False
    if is_literal:
        return said[0] not in known.determiners

    return bool(known.openings.width_at(said, 0))


def _unquoted(whole: str) -> str:
    said = whole.strip(_EDGES)
    if quoted.find_spans(said):
        said = " ".join(quoted.strip_quotation_marks(said.split()))

    return re.sub(r"\s+", " ", said).replace("\\", "\\\\").replace('"', "'")
