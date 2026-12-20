from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import parse_qsl, urlsplit

from . import lang, playback, privacy
from .actions import VERBS, Action
from .snapshot import Snapshot
from .pack import _Pack
from .site_urls import _SITES

if TYPE_CHECKING:
    from .fast import Step

Clause = tuple[str, int, list[str], list[str], str]
MAX_REQUEST_LENGTH = 480
MAX_SUBJECT_WORDS = 10
MAX_DIGITS = 6
UNSAFE_SOURCE = re.compile(r"[@/\\={}<>]|\w[.:]\w")


@dataclass(frozen=True)
class Reference:
    code: str
    source: tuple[str, ...]
    before: str
    after: str
    description: str = ""


def question(code: str) -> str:
    """Ask for a topic without repeating potentially sensitive speech."""
    return lang.load(code).fast.get("reference_question") or lang.load("en").fast["reference_question"]


def _reference(pack: _Pack, clause: Clause, contextual: bool) -> tuple[int, int] | None:
    kind, _, tokens, _, after = clause
    if kind not in {"search", "play"} or not (pack.search_references | pack.topic_modifiers).intersection(tokens):
        return None

    raw, inside = playback.site_tokens(after)
    _, subject = playback.split_named_site(playback.PlaybackContext(pack, _SITES), raw, inside)
    query, video = playback.query(pack, subject)
    parts = lang.fold(query).split()
    if not parts or (kind == "play" and not video):
        return None

    if parts[-1] in pack.search_references and (len(parts) == 1 or parts[-2] in pack.reference_joins):
        phrase = parts[-1:]
    elif parts[0] in pack.topic_modifiers and 2 <= len(parts) <= 4:
        phrase = parts
    elif contextual and parts[0] in pack.search_references and len(parts) == 2:
        phrase = parts
    else:
        return None

    matches = list(playback.TOKEN.finditer(after))
    words = list(map(lang.fold, raw))
    spans = [(match.start(), matches[index + len(phrase) - 1].end()) for index, match in enumerate(matches)
             if words[index:index + len(phrase)] == phrase and inside.isdisjoint(range(index, index + len(phrase)))]

    return spans[0] if len(spans) == 1 else None


def detect(pack: _Pack, clauses: list[Clause], text: str) -> Reference | None:
    """Keep a dependent query together with its context until the final transcript."""
    for index, clause in enumerate(clauses):
        position = _reference(pack, clause, index > 0)
        if position is None:
            continue

        missing = Reference(pack.code, (), "", "")
        if len(clauses) == 1:
            _, width, _, raw, after = clause
            start, end = position
            description = " ".join(playback.TOKEN.findall(after[start:end])[1:])
            before = " ".join(raw[:width]) + " " + after[:start]
            return Reference(pack.code, (), before, after[end:], description)
        if index != 1 or len(clauses) != 2 or clauses[0][0] != "none":
            return missing
        source = clauses[0][3]
        if not _usable(pack, source, text):
            return missing

        _, width, _, raw, after = clause
        start, end = position
        before = " ".join(raw[:width]) + " " + after[:start]
        return Reference(pack.code, tuple(source), before, after[end:])

    return None


def _usable(pack: _Pack, source: list[str], text: str) -> bool:
    if len(text) > MAX_REQUEST_LENGTH or UNSAFE_SOURCE.search(text) or privacy.is_sensitive_text(text):
        return False

    tokens = [lang.fold(word) for word in source]
    if pack.conj.occurs_in(tokens) or sum(character.isdigit() for word in tokens for character in word) > MAX_DIGITS:
        return False

    return bool(tokens)


def _subject(source: tuple[str, ...], proposal: str, code: str) -> str:
    """Only copy an uninterrupted subject from the speaker's own preceding clause."""
    if not proposal or len(proposal) > MAX_REQUEST_LENGTH or proposal.strip() == "NONE":
        return ""

    if proposal.partition(" ")[0] in VERBS or "\n" in proposal or UNSAFE_SOURCE.search(proposal):
        return ""

    spoken = tuple(map(lang.fold, source))
    predicted = tuple(playback.TOKEN.findall(lang.fold(proposal)))
    articles = set(map(lang.fold, lang.load(code).fast.get("articles", ())))
    for start in range(max(0, len(source) - MAX_SUBJECT_WORDS), len(source)):
        tail = spoken[start:]
        if tail[0] in articles or not any(letter.isalpha() for word in tail for letter in word):
            continue
        if any(predicted[offset:offset + len(tail)] == tail for offset in range(len(predicted))):
            return " ".join(source[start:]) if start or len(source) == 1 else ""

    return ""


def extract(brain: object, text: str, source: tuple[str, ...], code: str, *, introduction: bool = False) -> str:
    """Validate a local span prediction against the speaker's own words."""
    if getattr(brain, "cloud", True) is not False:
        return ""
    generate = getattr(brain, "resolve_reference", None)
    if introduction:
        generate = getattr(brain, "introduce_topic", generate)
    if not callable(generate):
        return ""

    try:
        proposal = generate(text)
    except (RuntimeError, ValueError, OSError):
        return ""

    if not isinstance(proposal, str):
        return ""
    subject = _subject(source, proposal, code)
    if introduction and subject:
        proposed = list(map(lang.fold, playback.TOKEN.findall(proposal)))
        articles = set(map(lang.fold, lang.load(code).fast.get("articles", ())))
        if proposed and proposed[0] in articles:
            proposed = proposed[1:]
        if proposed != list(map(lang.fold, subject.split())):
            return ""
    return subject


def resolve(step: Step, brain: object, previous: str = "") -> str:
    """Bind one topic slot, never replacing the requested action or destination."""
    ref = step.reference
    if not ref or not ref.before or getattr(brain, "cloud", True) is not False:
        return ""

    subject = extract(brain, step.text, ref.source, ref.code) if ref.source else previous
    if not subject:
        return ""

    return f'{ref.before}"{subject}"{ref.after}'


def unquoted(text: str, code: str) -> frozenset[str]:
    """Identify possible references for checking model-proposed search terms."""
    if code not in lang.available():
        return frozenset()

    terms = set(map(lang.fold, lang.load(code).fast.get("search_references", ())))
    tokens, inside = playback.site_tokens(text)
    return frozenset(lang.fold(token) for index, token in enumerate(tokens) if index not in inside) & terms


def unresolved(action: Action, screen: Snapshot, terms: frozenset[str]) -> bool:
    """Prevent a planner from submitting only a spoken reference as a query."""
    if not terms or not action.text:
        return False

    if action.verb == "open_url":
        try:
            values = parse_qsl(urlsplit(action.text).query, max_num_fields=128)
        except ValueError:
            return True
        return any(lang.fold(value.strip()) in terms for _, value in values)

    if action.verb not in ("type", "paste") or lang.fold(action.text.strip()) not in terms:
        return False

    target = screen.get(action.target) if action.target is not None else None
    if target is None:
        return any(item.focused and item.kind == "searchfield" for item in screen.elements)

    return target.kind == "searchfield"
