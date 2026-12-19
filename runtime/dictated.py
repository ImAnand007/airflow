from __future__ import annotations

from functools import lru_cache

from . import lang as L

_EDGES = "\"'“”«».,;:!?¡¿"


@lru_cache(maxsize=8)
def determiners(code: str) -> frozenset[str]:
    try:
        return frozenset(L.fold(str(word)) for word in L.load(code).fast.get("determiners") or [])
    except KeyError:
        return frozenset()


def whole(said: str, typed: str, code: str) -> str:
    """The text a small model wants typed, with the article it left off put back.

    The model tends to drop the article that opens what was dictated ("escribí el veloz
    murciélago" comes back as "veloz murciélago"). When the typed words are in the sentence right
    after one or more determiners, and something (the verb) comes before those, they are part of
    the text.
    """
    words = said.split()
    heard = [L.fold(word.strip(_EDGES)) for word in words]
    wanted = [L.fold(word.strip(_EDGES)) for word in typed.split()]
    if not wanted:
        return typed
    known = determiners(code)
    for at in range(1, len(heard) - len(wanted) + 1):
        if heard[at:at + len(wanted)] != wanted:
            continue
        first = at
        while first > 1 and heard[first - 1] in known:
            first -= 1
        if first == at:
            return typed
        return " ".join(word.strip(_EDGES) for word in words[first:at]) + " " + typed
    return typed
