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
MINIMUM_CONSENSUS_SUPPORT = 0.5
MINIMUM_CONSENSUS_LEAD = 9.0
MINIMUM_CONSENSUS_SCORE = -20.0
MAXIMUM_CONSENSUS_DEFICIT = 18.0
MINIMUM_REPLAY_SCORE = -8.0
MINIMUM_REPLAY_SUPPORT = 0.75
MAXIMUM_STEM_DEFICIT = 1.0
MINIMUM_REPLAY_LEAD = 10.0
MINIMUM_VERB_LENGTH = 4


@dataclass(frozen=True)
class Candidate:
    name: str
    label: str
    support: float
    divergent: bool = False


@dataclass(frozen=True)
class Comparison:
    prefix: str
    phrases: list[str]
    candidates: list[Candidate]

    def select(self, scores: list[float], *, replay: bool = False) -> str:
        """Require acoustic separation, spelling support and an open-vocabulary rejection option."""
        if len(scores) != len(self.phrases) or not all(math.isfinite(score) and score <= 0 for score in scores):
            return ""

        original, *options = scores
        rank = sorted(range(len(options)), key=options.__getitem__, reverse=True)
        best = options[rank[0]]
        lead = best - options[rank[1]] if len(rank) > 1 else 0.0
        chosen = self.candidates[rank[0]]
        if chosen.support < MINIMUM_SUPPORT:
            return ""
        if chosen.divergent and (
            best < max(MINIMUM_REPLAY_SCORE, original - MAXIMUM_STEM_DEFICIT) or lead < MINIMUM_REPLAY_LEAD
        ):
            return ""
        if replay:
            strong = best >= MINIMUM_REPLAY_SCORE and best >= original - MAXIMUM_DEFICIT
            aligned = rank[0] == 0 and chosen.support >= MINIMUM_REPLAY_SUPPORT and best >= MINIMUM_SCORE
            if lead >= MINIMUM_REPLAY_LEAD and (strong or aligned and best >= original - MAXIMUM_CONSENSUS_DEFICIT):
                return chosen.name
            return ""

        if len(rank) > 1 and lead < MINIMUM_LEAD:
            return ""
        if best < original and len(rank) > 1 and chosen.support <= self.candidates[1].support:
            return ""
        if best >= MINIMUM_SCORE and best >= original - MAXIMUM_DEFICIT:
            return chosen.name

        # Rare spellings can lose to common words even when both rankings favor the same app.
        consensus = rank[0] == 0 and chosen.support >= MINIMUM_CONSENSUS_SUPPORT
        distinct = len(rank) > 1 and chosen.support > self.candidates[1].support and lead >= MINIMUM_CONSENSUS_LEAD
        if consensus and distinct and best >= max(MINIMUM_CONSENSUS_SCORE, original - MAXIMUM_CONSENSUS_DEFICIT):
            return chosen.name
        return ""


def _support(subject: str, compact: str) -> float:
    shared = len(commonprefix((subject, compact)))
    if shared >= MINIMUM_SHARED_PREFIX and subject != compact:
        endings = SequenceMatcher(None, subject[shared:], compact[shared:])
        if endings.ratio() < MINIMUM_SUPPORT:
            return 0.0
    return SequenceMatcher(None, subject, compact).ratio()


def _spelling(subject: str, compact: str, allow_stem: bool) -> tuple[float, bool]:
    support = _support(subject, compact)
    if allow_stem and not support and _shares_stem(subject, compact):
        return SequenceMatcher(None, subject, compact).ratio(), True
    return support, False


def _shortlist(installed: dict[str, str], subject: str, *, previous: str = "", fused: str = "") -> list[Candidate]:
    choices: dict[str, Candidate] = {}
    for name, path in installed.items():
        compact = name.replace(" ", "")
        if not 3 <= len(compact) <= MAXIMUM_CHARACTERS or not compact.isalnum():
            continue
        if abs(len(compact) - len(subject)) > max(len(compact), len(subject)) // 2:
            continue

        allow_stem = not previous and " " not in name
        support, divergent = _spelling(subject, compact, allow_stem)
        if fused:
            merged = _spelling(fused + subject, compact, allow_stem)
            if merged[0] > support:
                support, divergent = merged
        if _shares_stem(subject[1:], compact):
            support = min(support, _support(subject[1:], compact))
        if previous and _shares_stem(subject, compact):
            support = max(support, _support(previous, compact))
        if path in choices and choices[path].support >= support:
            continue
        stem = PurePath(path).stem
        label = stem if lang.fold(stem) == name else name.title()
        choices[path] = Candidate(name, label, support, divergent)

    return sorted(choices.values(), key=lambda option: (-option.support, option.name))[:MAXIMUM_CHOICES]


def _verb_prefixes(openings: list[str], folded: str) -> list[str]:
    return [verb for verb in openings if len(verb) >= MINIMUM_VERB_LENGTH and folded.startswith(lang.fold(verb))]


def _opening(prefix: str, code: str) -> str:
    openings = lang.load(code).fast["verbs"]["open"]
    folded = lang.fold(prefix)
    exact = next((verb for verb in openings if lang.fold(verb) == folded), None)
    if exact:
        return exact.capitalize()
    starts = _verb_prefixes(openings, folded)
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
    known_site = target in config()["sites"] and target not in router._apps_index()
    if known_site or target in pack.aliases or target in pack.search_references:
        return None

    prefix = " ".join(raw[:width])
    subject = target.replace(" ", "")
    canonical = _opening(prefix, code)
    fused = lang.fold(prefix).removeprefix(lang.fold(canonical))
    choices = _shortlist(router._apps_index(), subject, fused=fused)
    if not choices:
        return None
    if choices[0].support < MINIMUM_SUPPORT and not any(
        _shares_stem(subject, candidate.name.replace(" ", "")) for candidate in choices
    ):
        return None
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


def _shares_stem(subject: str, compact: str) -> bool:
    return len(commonprefix((subject, compact))) >= MINIMUM_SHARED_PREFIX


def replay_comparison(router: Router, text: str, code: str, first: str) -> Comparison | None:
    """Recover a verb boundary only when a second transcript starts with a full opening verb."""
    if not text or len(text) > MAXIMUM_CHARACTERS or privacy.is_sensitive_text(text):
        return None
    if negation.guard(text, code).holds:
        return None

    clauses = router.clauses(text, code)
    if len(clauses) != 1 or clauses[0][0] not in ("none", "open"):
        return None
    _, width, tokens, raw, _ = clauses[0]
    if not tokens or len(tokens) > 5:
        return None
    fused = ""
    if width:
        spoken = " ".join(raw[:width])
        prefix = _opening(spoken, code)
        fused = lang.fold(spoken).removeprefix(lang.fold(prefix))
        pack = router.pack(code)
        target = " ".join(tokens[width:])
        if target in pack.references or target in pack.search_references or target in pack.aliases:
            return None
        subject = "".join(tokens[width:])
    else:
        verbs = lang.load(code).fast["verbs"]["open"]
        matches = _verb_prefixes(verbs, tokens[0])
        if not matches:
            return None
        prefix = max(matches, key=len).capitalize()
        subject = "".join(tokens)[len(lang.fold(prefix)):]

    if not 3 <= len(subject) <= MAXIMUM_CHARACTERS or not subject.isalnum():
        return None

    previous = "".join(lang.fold(word) for word in first.split()[1:]).strip(".,!?")
    choices = _shortlist(router._apps_index(), subject, previous=previous, fused=fused)
    if len(choices) < 2 or choices[0].support < MINIMUM_SUPPORT:
        return None
    return Comparison(prefix, [text] + [f"{prefix} {option.label}." for option in choices], choices)
