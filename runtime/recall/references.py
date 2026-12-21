from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache
from itertools import product
from pathlib import Path
from typing import Iterable, NamedTuple

import yaml

from ..lang import ROOT, fold
from .clean import field_line, words

DATA_PATH = Path(ROOT, "data", "recall.yaml")
_WORD = re.compile(r"[^\W_]+")
_CLAUSE_BREAKS = ".,;:!?¡¿()[]\n"
_CLAUSE_WORDS = frozenset({"and", "but", "or", "then", "y", "e", "o", "pero", "sino"})
_QUOTE_OPENERS = {'"': '"', "'": "'", "“": "”", "«": "»", "‹": "›", "‘": "'", "‚": "'", "„": "“"}
_QUOTE_DELIMITERS = frozenset('"\'“”«»‹›‘’‚„')


@dataclass(frozen=True)
class Marker:
    before: tuple[str, ...]
    after: tuple[str, ...]


@dataclass(frozen=True)
class Reference:
    """One language's explicit memory markers, negations and fenced note lead."""

    markers: tuple[Marker, ...]
    lead: str
    negations: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class Attachment:
    reference: Reference
    key: str


class _Token(NamedTuple):
    text: str
    start: int
    end: int


class _Span(NamedTuple):
    start: int
    end: int


@dataclass(frozen=True)
class _Scan:
    raw: str
    text: str
    tokens: tuple[_Token, ...]
    terms: tuple[str, ...]

    def can_attach(self, marker: Marker) -> bool:
        if marker.before and marker.after:
            width = len(marker.before)
            return any(
                _contains(self.terms[start + width + 1:], marker.after)
                for start in _phrase_starts(self.terms, marker.before)
                if start + width < len(self.terms)
            )
        phrase = marker.before or marker.after
        starts = _phrase_starts(self.terms, phrase)
        if not marker.before:
            return any(start > 0 for start in starts)
        return any(start + len(phrase) < len(self.terms) for start in starts)

    def is_attached(self, marker: Marker, span: _Span) -> bool:
        if len(marker.before) > span.start:
            return False
        if self.terms[span.start - len(marker.before):span.start] != marker.before:
            return False
        if self.terms[span.end:span.end + len(marker.after)] != marker.after:
            return False
        return bool(marker.before or marker.after)

    def is_quoted(self, span: _Span) -> bool:
        if _has_raw_quoting(self.raw):
            return True
        start = self.tokens[span.start].start
        end = self.tokens[span.end - 1].end
        active = ""
        inside_at_start = False
        for index, character in enumerate(self.text[:end]):
            inside_at_start = inside_at_start or (index == start and bool(active))
            if _is_apostrophe(self.text, index):
                continue
            if active and character == active:
                if index >= start:
                    return True
                active = ""
            elif character in _QUOTE_OPENERS:
                if index >= start:
                    return True
                active = _QUOTE_OPENERS[character]
            elif character in _QUOTE_DELIMITERS and index >= start:
                return True
        return inside_at_start or bool(active)

    def is_negated(self, negations: tuple[tuple[str, ...], ...], span: _Span) -> bool:
        prefix = self.terms[self.clause_start(span.start):span.start]
        return any(_contains(prefix, phrase) for phrase in negations)

    def clause_start(self, index: int) -> int:
        for position in range(index - 1, -1, -1):
            gap = self.text[self.tokens[position].end:self.tokens[position + 1].start]
            if any(character in _CLAUSE_BREAKS for character in gap):
                return position + 1
            if self.tokens[position].text in _CLAUSE_WORDS:
                return position + 1
        return 0


def has_marker(command: str) -> bool:
    """Whether the command could carry an explicit memory marker around a key."""
    scan = _scan(command)
    if not scan.tokens:
        return False
    return any(
        scan.can_attach(marker)
        for reference in load_references()
        for marker in reference.markers
    )


def attached_references(command: str, keys: Iterable[str]) -> tuple[Attachment, ...]:
    """Every unquoted, unnegated explicit memory attachment to a full stored key."""
    scan = _scan(command)
    phrases = _key_phrases(keys)
    if not scan.tokens or not phrases:
        return ()

    attachments: list[Attachment] = []
    seen: set[tuple[int, str, int, int]] = set()
    for index, reference in enumerate(load_references()):
        for key, span in _attachments_for_reference(scan, reference, phrases):
            identity = (index, key, span.start, span.end)
            if identity in seen:
                continue
            seen.add(identity)
            attachments.append(Attachment(reference, key))
    return tuple(attachments)


def _attachments_for_reference(
    scan: _Scan,
    reference: Reference,
    phrases: tuple[tuple[str, tuple[str, ...]], ...],
) -> list[tuple[str, _Span]]:
    found: list[tuple[str, _Span]] = []
    for marker, (key, phrase) in product(reference.markers, phrases):
        for start in _phrase_starts(scan.terms, phrase):
            span = _Span(start, start + len(phrase))
            if scan.is_attached(marker, span) and _is_unquoted_unnegated(scan, reference, span):
                found.append((key, span))
    return found


def _is_unquoted_unnegated(scan: _Scan, reference: Reference, span: _Span) -> bool:
    if scan.is_quoted(span):
        return False
    return not scan.is_negated(reference.negations, span)


@cache
def load_references() -> tuple[Reference, ...]:
    """The explicit memory reference phrases and note leads, read once from data/recall.yaml."""
    raw = yaml.safe_load(DATA_PATH.read_text(encoding="utf-8")) or {}
    languages = raw.get("languages") if isinstance(raw, dict) else None
    if not isinstance(languages, dict) or not languages:
        raise ValueError("recall references must map at least one language")
    return tuple(_parse_language(entry) for entry in languages.values())


def _parse_language(raw: object) -> Reference:
    if not isinstance(raw, dict):
        raise ValueError("each recall language must be a mapping")
    lead = raw.get("lead")
    if not isinstance(lead, str) or not lead.strip():
        raise ValueError("each recall language needs a lead sentence")
    markers = _markers(raw.get("markers"))
    negations = _text_phrases(raw.get("negations"), "negation")
    return Reference(markers=markers, lead=lead, negations=negations)


def _markers(raw: object) -> tuple[Marker, ...]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("each recall language needs marker phrases")
    markers = {_marker(entry) for entry in raw}
    ordered = sorted(markers, key=lambda marker: (len(marker.before) + len(marker.after), marker.before, marker.after))
    return tuple(ordered)


def _marker(raw: object) -> Marker:
    if not isinstance(raw, dict):
        raise ValueError("each recall marker must be a mapping with before or after")
    if set(raw) - {"before", "after"}:
        raise ValueError("recall markers only allow before and after words")
    before = _marker_words(raw["before"]) if "before" in raw else ()
    after = _marker_words(raw["after"]) if "after" in raw else ()
    if not before and not after:
        raise ValueError("each recall marker needs before or after words")
    return Marker(before=before, after=after)


def _marker_words(raw: object) -> tuple[str, ...]:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("recall marker words must be text")
    phrase = words(raw)
    if not phrase:
        raise ValueError("recall marker words cannot be empty")
    return phrase


def _text_phrases(raw: object, label: str) -> tuple[tuple[str, ...], ...]:
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"each recall language needs {label} phrases")
    phrases: set[tuple[str, ...]] = set()
    for entry in raw:
        if not isinstance(entry, str):
            raise ValueError(f"recall {label} must be strings")
        phrase = words(entry)
        if not phrase:
            raise ValueError(f"recall {label} cannot be empty")
        phrases.add(phrase)
    return tuple(sorted(phrases, key=len, reverse=True))


def _scan(command: str) -> _Scan:
    if not isinstance(command, str):
        return _Scan("", "", (), ())
    try:
        text = fold(field_line(command))
    except ValueError:
        return _Scan(command, "", (), ())
    tokens = tuple(_Token(match.group(), match.start(), match.end()) for match in _WORD.finditer(text))
    terms = tuple(token.text for token in tokens)
    return _Scan(command, text, tokens, terms)


def _key_phrases(keys: Iterable[str]) -> tuple[tuple[str, tuple[str, ...]], ...]:
    phrases: dict[str, tuple[str, ...]] = {}
    for key in keys:
        phrase = words(key)
        if phrase:
            phrases[key] = phrase
    return tuple(sorted(phrases.items(), key=lambda entry: (-len(entry[1]), entry[0])))


def _has_raw_quoting(command: str) -> bool:
    if "`" in command or "<|" in command:
        return True
    return any(line.lstrip().startswith(">") for line in command.splitlines())


def _is_apostrophe(text: str, index: int) -> bool:
    if text[index] != "'" or index == 0 or index == len(text) - 1:
        return False
    return text[index - 1].isalnum() and text[index + 1].isalnum()


def _contains(tokens: tuple[str, ...], phrase: tuple[str, ...]) -> bool:
    return bool(_phrase_starts(tokens, phrase))


def _phrase_starts(tokens: tuple[str, ...], phrase: tuple[str, ...]) -> list[int]:
    width = len(phrase)
    if width == 0 or width > len(tokens):
        return []
    return [start for start in range(len(tokens) - width + 1) if tokens[start:start + width] == phrase]
