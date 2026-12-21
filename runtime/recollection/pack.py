from __future__ import annotations

from dataclasses import dataclass
from functools import cache

from ..lang import document
from .words import Phrase, words


@dataclass(frozen=True)
class Replies:
    remembered: str
    updated: str
    value: str
    missing: str
    forgotten: str
    cleared: str
    invalid: str
    refused: str
    unavailable: str


@dataclass(frozen=True)
class Pack:
    articles: frozenset[str]
    non_keys: frozenset[str]
    negations: frozenset[str]
    negation_leads: frozenset[str]
    markers: tuple[Phrase, ...]
    exclusions: tuple[Phrase, ...]
    clause_joiners: tuple[Phrase, ...]
    fillers: tuple[Phrase, ...]
    remember_openers: tuple[Phrase, ...]
    remember_joiners: tuple[Phrase, ...]
    edit_openers: tuple[Phrase, ...]
    edit_joiners: tuple[Phrase, ...]
    ask_openers: tuple[Phrase, ...]
    forget_prefixes: tuple[Phrase, ...]
    forget_suffixes: tuple[Phrase, ...]
    clear_phrases: tuple[Phrase, ...]
    replies: Replies


def _mapping(block: dict[str, object], name: str) -> dict[str, object]:
    section = block.get(name)
    if not isinstance(section, dict):
        raise ValueError(f"recollection lacks the {name} mapping")

    return section


def _string_phrases(raw: object, name: str) -> tuple[Phrase, ...]:
    if not isinstance(raw, list) or any(not isinstance(entry, str) for entry in raw):
        raise ValueError(f"recollection {name} must be a list of phrases")

    found = {words(entry) for entry in raw}
    return tuple(sorted((phrase for phrase in found if phrase), key=len, reverse=True))


def _nonempty_phrases(raw: object, name: str) -> tuple[Phrase, ...]:
    found = _string_phrases(raw, name)
    if not found:
        raise ValueError(f"recollection {name} cannot be empty")

    return found


def _required_phrases(block: dict[str, object], section: str, name: str) -> tuple[Phrase, ...]:
    return _nonempty_phrases(_mapping(block, section).get(name), f"{section}.{name}")


def _single_words(raw: object, name: str) -> frozenset[str]:
    phrases = _string_phrases(raw, name)
    if any(len(phrase) != 1 for phrase in phrases):
        raise ValueError(f"recollection {name} must hold single words")

    return frozenset(phrase[0] for phrase in phrases)


def _required_list(block: dict[str, object], name: str) -> tuple[Phrase, ...]:
    return _nonempty_phrases(block.get(name), name)


def _fillers(pack: dict[str, object]) -> tuple[Phrase, ...]:
    fast = pack.get("fast")
    raw = fast.get("fillers") if isinstance(fast, dict) else None
    if not isinstance(raw, list):
        return ()

    return _string_phrases(raw, "fast.fillers")


def _reply(section: dict[str, object], name: str, *, is_write: bool = False) -> str:
    raw = section.get(name)
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"recollection replies.{name} must be a sentence")
    if is_write and "{value}" in raw:
        raise ValueError(f"recollection replies.{name} must not echo the value")

    return raw


def _replies(block: dict[str, object]) -> Replies:
    section = _mapping(block, "replies")

    return Replies(
        remembered=_reply(section, "remembered", is_write=True),
        updated=_reply(section, "updated", is_write=True),
        value=_reply(section, "value"),
        missing=_reply(section, "missing"),
        forgotten=_reply(section, "forgotten", is_write=True),
        cleared=_reply(section, "cleared", is_write=True),
        invalid=_reply(section, "invalid"),
        refused=_reply(section, "refused"),
        unavailable=_reply(section, "unavailable"),
    )


def _build(block: dict[str, object], pack: dict[str, object]) -> Pack:
    return Pack(
        articles=_single_words(block.get("articles"), "articles"),
        non_keys=_single_words(block.get("non_keys"), "non_keys"),
        negations=_single_words(block.get("negations"), "negations"),
        negation_leads=_single_words(block.get("negation_leads"), "negation_leads"),
        markers=_required_list(block, "markers"),
        exclusions=_required_list(block, "exclusions"),
        clause_joiners=_required_list(block, "clause_joiners"),
        fillers=_fillers(pack),
        remember_openers=_required_phrases(block, "remember", "openers"),
        remember_joiners=_required_phrases(block, "remember", "joiners"),
        edit_openers=_required_phrases(block, "edit", "openers"),
        edit_joiners=_required_phrases(block, "edit", "joiners"),
        ask_openers=_required_phrases(block, "ask", "openers"),
        forget_prefixes=_required_phrases(block, "forget", "prefixes"),
        forget_suffixes=_string_phrases(_mapping(block, "forget").get("suffixes"), "forget.suffixes"),
        clear_phrases=_required_phrases(block, "clear", "phrases"),
        replies=_replies(block),
    )


@cache
def load_pack(language: str) -> Pack | None:
    """The validated recollection grammar of a language, or None when it has none."""
    try:
        document_data = document(language)
    except KeyError:
        return None
    block = document_data.get("recollection")
    if not isinstance(block, dict):
        return None

    return _build(block, document_data)
