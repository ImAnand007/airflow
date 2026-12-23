from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import yaml

from benchmark.instant.schema import Case
from runtime.lang import ROOT

FOLDER = Path(ROOT) / "data" / "eval" / "instant"
LANGUAGES = ("es", "en")
PARTS = ("development", "second", "heldout", "roads")
_CHOICE = " | "


def path(part: str, language: str) -> Path:
    """The file one part of the list is kept in."""
    return FOLDER / (f"{language}.yaml" if part == PARTS[0] else f"{part}.{language}.yaml")


def load(part: str, languages: Iterable[str] = LANGUAGES) -> list[Case]:
    """Every case of one part of the list, checked as it is read."""
    cases: list[Case] = []
    for language in languages:
        scenes = yaml.safe_load(path(part, language).read_text(encoding="utf-8"))
        cases.extend(_case(language, scene, group, entry)
                     for scene, groups in scenes.items() for group, entries in groups.items() for entry in entries)

    return cases


def _case(language: str, scene: str, group: str, entry: object) -> Case:
    if isinstance(entry, str):
        return Case(language, scene, group, entry, ())
    if not isinstance(entry, list) or len(entry) < 2 or not all(isinstance(part, str) for part in entry):
        raise ValueError(f"a case is a text, or a text and its lines: {entry!r}")

    said, *steps = entry

    return Case(language, scene, group, said, tuple(tuple(step.split(_CHOICE)) for step in steps))
