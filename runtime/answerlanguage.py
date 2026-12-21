import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from .lang import ROOT, available, document, fold


@dataclass(frozen=True)
class Phrases:
    lookup: str
    fields: dict[str, list[str]]
    advice: str
    draft: str
    inspect: str
    inspection: str
    editor: str
    comment: str
    reveal: str
    field: str
    no_submission: str
    explicit: str
    blocked: str
    no_evidence: str


@cache
def settings() -> dict[str, Phrases]:
    """Load the packaged answer rules and their localized responses."""
    rules = yaml.safe_load(Path(ROOT, 'data', 'answers.yaml').read_text(encoding='utf-8'))
    languages = {}
    defaults = next(iter(rules['languages'].values()))
    for code in available():
        patterns = rules['languages'].get(code, defaults)
        pack = document(code)['answers']
        languages[code] = Phrases(**patterns, no_evidence=pack['no_evidence'])

    return languages


def phrases(code: str) -> Phrases:
    """Resolve the requested language from the bundled packs."""
    languages = settings()

    return languages.get(code) or next(iter(languages.values()))


def matches(pattern: str, text: str) -> bool:
    """Match a whole localized expression."""
    return bool(re.search(rf'\b(?:{pattern})\b', fold(text)))
