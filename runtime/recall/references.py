from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from ..lang import ROOT
from .clean import words

DATA_PATH = Path(ROOT, "data", "recall.yaml")


@dataclass(frozen=True)
class Reference:
    """One language's explicit memory marker phrases and fenced note lead."""

    markers: tuple[tuple[str, ...], ...]
    lead: str


def matching_reference(command: str) -> Reference | None:
    """The language reference whose whole-word marker appears in the command, or None."""
    tokens = words(command)
    if not tokens:
        return None

    return next(
        (
            reference
            for reference in load_references()
            if any(_contains(tokens, marker) for marker in reference.markers)
        ),
        None,
    )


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

    return Reference(markers=_marker_phrases(raw.get("markers")), lead=lead)


def _marker_phrases(raw: object) -> tuple[tuple[str, ...], ...]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("each recall language needs marker phrases")
    if any(not isinstance(entry, str) for entry in raw):
        raise ValueError("recall markers must be strings")

    phrases = {words(entry) for entry in raw}
    if not all(phrases):
        raise ValueError("recall markers cannot be empty")

    return tuple(sorted(phrases, key=len, reverse=True))


def _contains(tokens: tuple[str, ...], phrase: tuple[str, ...]) -> bool:
    width = len(phrase)
    if width > len(tokens):
        return False

    return any(tokens[start:start + width] == phrase for start in range(len(tokens) - width + 1))
