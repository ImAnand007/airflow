from __future__ import annotations

from functools import lru_cache

from .. import lang as L
from .credential_context import is_contextual_non_secret
from .secret_placed import find_placed
from .secret_spans import TOKEN, Masking, Vocabulary, find_value


def mask_secrets(text: str, lang: str) -> tuple[str, list[str]]:
    """Mask every announced credential value as {secret.N} and return the text and values."""
    context = Masking(text, list(TOKEN.finditer(text)), _vocabulary(lang))
    pieces: list[str] = []
    secrets: list[str] = []
    last = 0
    index = 0
    while index < len(context.tokens):
        placed = find_placed(context, index)
        if placed is not None and placed.found is None:
            index = placed.next_index
            continue
        if placed is None and is_contextual_non_secret(context.tokens, index, lang):
            index += 1
            continue
        found = placed.found if placed is not None else find_value(context, index, last)
        if found is None or found.start < last:
            index += 1
            continue
        pieces.append(text[last:found.start])
        if found.value not in secrets:
            secrets.append(found.value)
        pieces.append(f"{{secret.{secrets.index(found.value) + 1}}}")
        last = found.end
        index = found.next_index
    pieces.append(text[last:])
    return "".join(pieces), secrets


@lru_cache(maxsize=None)
def _vocabulary(lang: str) -> Vocabulary:
    primary = L.load(lang)
    packs = (primary, *(L.load(code) for code in L.fallbacks() if code != lang))
    fast = primary.fast or {}

    # Other-language verbs and articles could cut or skip a real value, so they stay local.
    verbs = _verbs(fast)
    joiners = _joiners(fast)

    return Vocabulary(
        terms=_combined_terms(primary),
        particles=_combined_words(packs, "secret_particles"),
        owners=_combined_words(packs, "secret_owners"),
        for_words=_combined_words(packs, "secret_for_words"),
        breaks=_combined_words(packs, "secret_value_breaks"),
        verbs=verbs,
        joiners=joiners,
        nonvalues=_combined_words(packs, "secret_nonvalues"),
        entry_verbs=_folded(fast.get("secret_entry_verbs")),
        conjunctions=_folded(fast.get("secret_conjunctions")),
        placements=_folded(fast.get("secret_placements")),
        field_words=_combined_words(packs, "secret_field_words"),
        ambiguous_terms=frozenset(L.fold(term) for pack in packs
                                  for term in (pack.fast or {}).get("secret_context_phrases") or {}),
    )


def _combined_terms(primary: L.LangPack) -> dict[str, list[tuple[str, ...]]]:
    phrases = {phrase for pack in L.all_packs() for phrase in _pack_terms(pack)}
    phrases.update(tuple(L.fold(term).split()) for term in primary.fast.get("local_secret_terms", ()))
    grouped: dict[str, list[tuple[str, ...]]] = {}
    for words in sorted(phrases, key=len, reverse=True):
        if words:
            grouped.setdefault(words[0], []).append(words)

    return grouped


def _pack_terms(pack: L.LangPack) -> set[tuple[str, ...]]:
    fast = pack.fast or {}
    items = [*(fast.get("secret_terms") or []), *(fast.get("secret_words") or [])]

    return {tuple(L.fold(str(item)).split()) for item in items}


def _combined_words(packs: tuple[L.LangPack, ...], key: str) -> frozenset[str]:
    words: set[str] = set()
    for pack in packs:
        fast = pack.fast or {}
        words.update(_folded(fast.get(key)))

    return frozenset(words)


def _verbs(fast: dict) -> frozenset[str]:
    groups = (fast.get("verbs") or {}).values()
    phrases = (L.fold(str(phrase)).split() for group in groups for phrase in group or [])

    return frozenset(parts[0] for parts in phrases if len(parts) == 1)


def _joiners(fast: dict) -> frozenset[str]:
    words = [*(fast.get("articles") or []), *(fast.get("secret_particles") or [])]

    return _folded(words)


def _folded(words: object) -> frozenset[str]:
    if not isinstance(words, list):
        return frozenset()
    return frozenset(L.fold(str(word)).strip() for word in words if str(word).strip())
