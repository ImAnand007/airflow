import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from .lang import ROOT, available, document, fold


@dataclass(frozen=True)
class Policy:
    picture_is_evidence: bool = True
    require_evidence_for_facts: bool = True


@dataclass(frozen=True)
class Phrases:
    profile: str
    workplace: str
    employer: str
    position: str
    employment: str
    present: str
    former: str
    workplace_reply: str
    workplace_unknown: str
    ignore: str
    site: str
    colors: str
    advice: str
    screen: str
    board: str
    feedback: str
    public: str
    repositories: str
    draft: str
    inspect: str
    inspection: str
    editor: str
    comment: str
    reveal: str
    field: str
    publish: str
    explicit: str
    standalone: str
    blocked: str
    advice_markers: tuple[str, ...]
    no_evidence: str
    repaired: str
    no_answer: str


@cache
def settings() -> tuple[Policy, dict[str, Phrases]]:
    """Load only packaged answer rules and their localized responses."""
    rules = yaml.safe_load(Path(ROOT, 'data', 'answers.yaml').read_text(encoding='utf-8'))
    languages = {}
    defaults = next(iter(rules['languages'].values()))
    for code in available():
        patterns = rules['languages'].get(code, defaults)
        pack = document(code)['answers']
        markers = tuple(fold(marker) for marker in pack['advice_markers'])
        languages[code] = Phrases(**patterns, advice_markers=markers, no_evidence=pack['no_evidence'],
                                  repaired=pack['repaired'], no_answer=pack['no_answer'])

    return Policy(**rules['policy']), languages


def phrases(code: str) -> Phrases:
    """Resolve the requested language from the bundled packs."""
    languages = settings()[1]

    return languages.get(code) or next(iter(languages.values()))


def matches(pattern: str, text: str) -> bool:
    """Match a whole localized expression."""
    return bool(re.search(rf'\b(?:{pattern})\b', fold(text)))
