from __future__ import annotations

import math
from dataclasses import dataclass
from difflib import SequenceMatcher
from os.path import commonprefix
from pathlib import PurePath

from . import lang, negation, privacy
from .fast import Router, config

MAXIMUM_CHOICES = 6
MAXIMUM_CHARACTERS = 48
MINIMUM_SUPPORT = 0.45
MINIMUM_SCORE = -16.0
MINIMUM_LEAD = 3.0
MAXIMUM_DEFICIT = 8.0
MINIMUM_SHARED_PREFIX = 4
MINIMUM_REMAINDER = 3


@dataclass(frozen=True)
class Candidate:
    name: str
    label: str
    support: float


@dataclass(frozen=True)
class Comparison:
    prefix: str
    phrases: list[str]
    candidates: list[Candidate]

    def select(self, scores: list[float]) -> str:
        """Require acoustic separation, spelling support and an open-vocabulary rejection option."""
        if len(scores) != len(self.phrases) or not all(math.isfinite(score) and score <= 0 for score in scores):
            return ""

        original, *options = scores
        best = max(options)
        if best < MINIMUM_SCORE or best < original - MAXIMUM_DEFICIT:
            return ""
        if sum(best - score < MINIMUM_LEAD for score in options) != 1:
            return ""
        chosen = self.candidates[options.index(best)]
        return chosen.name if chosen.support >= MINIMUM_SUPPORT else ""


def _support(subject: str, compact: str) -> float:
    shared = len(commonprefix((subject, compact)))
    if shared >= MINIMUM_SHARED_PREFIX and max(len(subject), len(compact)) - shared >= MINIMUM_REMAINDER:
        endings = SequenceMatcher(None, subject[shared:], compact[shared:])
        if endings.ratio() < MINIMUM_SUPPORT:
            return 0.0
    return SequenceMatcher(None, subject, compact).ratio()


def _shortlist(installed: dict[str, str], subject: str) -> list[Candidate]:
    choices: dict[str, Candidate] = {}
    for name, path in installed.items():
        compact = name.replace(" ", "")
        if not 3 <= len(compact) <= MAXIMUM_CHARACTERS or not compact.isalnum():
            continue
        if abs(len(compact) - len(subject)) > max(len(compact), len(subject)) // 2:
            continue

        support = _support(subject, compact)
        if path in choices and choices[path].support >= support:
            continue
        stem = PurePath(path).stem
        label = stem if lang.fold(stem) == name else name.title()
        choices[path] = Candidate(name, label, support)

    return sorted(choices.values(), key=lambda option: (-option.support, option.name))[:MAXIMUM_CHOICES]


def _opening(prefix: str, code: str) -> str:
    openings = lang.load(code).fast["verbs"]["open"]
    folded = lang.fold(prefix)
    exact = next((verb for verb in openings if lang.fold(verb) == folded), None)
    if exact:
        return exact.capitalize()
    starts = [verb for verb in openings if len(verb) >= 4 and folded.startswith(lang.fold(verb))]
    return max(starts, key=len).capitalize() if starts else prefix


def prepare(router: Router, text: str, code: str) -> Comparison | None:
    """Keep the spoken verb fixed while comparing plausible installed app names."""
    if not text or len(text) > MAXIMUM_CHARACTERS or privacy.is_sensitive_text(text):
        return None
    if negation.guard(text, code).holds:
        return None
    clauses = router.clauses(text, code)
    if len(clauses) != 1 or clauses[0][0] != "open":
        return None

    _, width, tokens, raw, _ = clauses[0]
    pack = router.pack(code)
    target = " ".join(tokens[width:])
    if not width or not target or len(tokens) - width > 4 or target in pack.references:
        return None
    if target in config()["sites"] or target in pack.aliases or target in pack.search_references:
        return None

    prefix = " ".join(raw[:width])
    subject = target.replace(" ", "")
    choices = _shortlist(router._apps_index(), subject)
    if not choices or choices[0].support < MINIMUM_SUPPORT:
        return None
    canonical = _opening(prefix, code)
    phrases = [text] + [f"{canonical} {option.label}." for option in choices]
    return Comparison(canonical, phrases, choices)


def confirmed(router: Router, comparison: Comparison, evidence: tuple[str, str]) -> str:
    """Require a single literal catalog launch after re-parsing the proposed name."""
    name, code = evidence
    if not name or name not in router._apps_index():
        return ""
    label = next((option.label for option in comparison.candidates if option.name == name), "")
    if not label:
        return ""
    command = f"{comparison.prefix} {label}"
    if negation.guard(command, code).holds:
        return ""

    parsed = router.parse(command, code, final=True)
    if len(parsed) != 1 or parsed[0].is_private or parsed[0].remembered or parsed[0].intent != "open":
        return ""
    line = parsed[0].line or ""
    return command if line.startswith("open_app ") and line == router.resolve(name, code) else ""
