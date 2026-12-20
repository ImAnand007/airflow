import re
from dataclasses import dataclass
from typing import Literal

from .answerlanguage import Phrases, Policy, matches, phrases, settings
from .snapshot import Snapshot
from .lang import fold

Source = Literal['snapshot', 'read', 'picture', 'advice', 'none']
_TOKEN = re.compile(r'\b\d+(?:[.,]\d+)+\b|\w+')
_WORD = re.compile(r'[a-z]+')
_SENTENCE = re.compile(r'(?<=[.!?;])\s+|\n+')


@dataclass(frozen=True)
class AnswerClaim:
    text: str
    is_fact: bool
    evidence_source: Source

    @property
    def has_evidence(self) -> bool:
        """Whether a source supports this claim."""
        return self.evidence_source != 'none'


@dataclass(frozen=True)
class EvidenceCheck:
    answer: str
    claims: list[AnswerClaim]
    any_evidence: bool
    picture_available: bool
    read_results: bool
    suggestion: str

    @property
    def all_facts_backed(self) -> bool:
        """Whether the answer passes the configured evidence policy."""
        return not self.suggestion


def _tokens(text: str, language: Phrases) -> set[str]:
    return set(_TOKEN.findall(fold(text))) - set(language.ignore.split())


def _numbers(tokens: set[str]) -> set[str]:
    return {token for token in tokens if token[0].isdigit()}


def words(text: str) -> list[str]:
    """Every run of letters in a text, folded and in order."""
    return _WORD.findall(fold(text))


def is_fact_claim(sentence: str, lang_code: str) -> bool:
    """Treat assertions as facts unless introduced as recommendations."""
    text = fold(sentence.strip(' *`\n'))
    markers = phrases(lang_code).advice_markers

    return bool(text) and not any(re.match(rf'{re.escape(marker)}\b', text) for marker in markers)


def visible_rows(snapshot: Snapshot | None) -> list[str]:
    """Keep visible labels paired with their non-sensitive field values."""
    if snapshot is None:
        return []

    rows = [f'{element.label} {element.value}'.strip() for element in snapshot.elements
            if not element.offscreen and not element.secure and element.kind not in ('menu', 'securefield')]

    return [row for row in rows + snapshot.texts if row.strip()]


def _field_groups(rows: list[str], language: Phrases) -> list[set[str]]:
    """Group consecutive field values until a label repeats or the record ends."""
    groups = []
    labels: set[str] = set()
    values: set[str] = set()
    for row in rows:
        label, separator, value = fold(row).partition(": ")
        if not separator or not label or label in labels:
            if len(labels) > 1:
                groups.append(values)
            labels, values = set(), set()
        if separator and label:
            labels.add(label)
            values.update(_tokens(value, language))
    if len(labels) > 1:
        groups.append(values)

    return groups


def _supports(claim: set[str], rows: list[set[str]], language: Phrases) -> bool:
    numbers = _numbers(claim)
    if not numbers:
        return bool(claim) and any(claim <= row for row in rows)

    words = claim - numbers
    subject = ' '.join(words)
    public = matches(language.public, subject)
    repositories = matches(language.repositories, subject)
    for row in rows:
        if not numbers <= row or (words and not words.intersection(row)):
            continue

        label = ' '.join(row)
        if public != matches(language.public, label):
            continue

        if repositories and (not matches(language.repositories, label) or len(_numbers(row)) != 1):
            continue

        return True

    return False


@dataclass(frozen=True)
class _Evidence:
    snapshot: list[set[str]]
    reads: list[set[str]]
    picture: bool
    fields: list[set[str]]

    def source(self, sentence: str, language: Phrases) -> Source:
        """Prefer explicit textual support over inferred visual support."""
        tokens = _tokens(sentence, language)
        if _supports(tokens, self.snapshot, language):
            return 'snapshot'

        if tokens and not _numbers(tokens) and any(tokens <= group for group in self.fields):
            return 'snapshot'

        if _supports(tokens, self.reads, language):
            return 'read'

        if not self.picture:
            return 'none'

        numbers = _numbers(tokens)
        words = tokens - numbers
        rows = self.snapshot + self.reads
        if numbers and any((not words or words.intersection(row)) and _numbers(row) for row in rows):
            return 'none'

        return 'picture'


def check_answer(answer_text: str, snapshot: Snapshot | None, read_results: list[str] | None,
                 picture_available: bool, lang_code: str, *, policy: Policy | None = None,
                 single_word_is_advice: bool = False) -> EvidenceCheck:
    """Check each screen assertion against the current turn's evidence.

    Args:
        answer_text: What the planner wants to tell the user.
        snapshot: The screen read before the answer.
        read_results: Notes read for this turn.
        picture_available: Whether a picture of the screen was taken.
        lang_code: Language of the answer.
        policy: Evidence rules to apply instead of the packaged ones.
        single_word_is_advice: Treat a one-word answer as a recommendation, not a fact.
    """
    policy = policy or settings()[0]
    language = phrases(lang_code)
    rows = visible_rows(snapshot)
    reads = [line for note in read_results or [] for line in note.splitlines() if line.strip()]
    evidence = _Evidence([_tokens(row, language) for row in rows], [_tokens(row, language) for row in reads],
                         picture_available and policy.picture_is_evidence, _field_groups(rows, language))
    claims = []
    for sentence in _SENTENCE.split(answer_text.strip()):
        if not sentence:
            continue

        advice = single_word_is_advice and len(words(sentence)) == 1
        fact = is_fact_claim(sentence, lang_code) and not advice
        needs_support = fact or bool(_numbers(_tokens(sentence, language)))
        source = evidence.source(sentence, language) if needs_support else 'advice'
        claims.append(AnswerClaim(sentence, fact, source))

    missing = policy.require_evidence_for_facts and any(not claim.has_evidence for claim in claims)

    return EvidenceCheck(answer_text.strip(), claims, bool(rows or reads or evidence.picture), picture_available,
                         bool(reads), language.no_evidence if missing else '')


def repair(answer_text: str, rejected_row: str, lang_code: str) -> str:
    """Remove only sentences matching the rejected row's normalized content."""
    language = phrases(lang_code)
    rejected = _tokens(rejected_row, language)
    sentences = _SENTENCE.split(answer_text.strip())
    kept = [sentence for sentence in sentences if not rejected <= _tokens(sentence, language)]
    if not rejected or len(kept) == len(sentences):
        return answer_text

    return language.repaired + (' '.join(kept) or language.no_answer)
