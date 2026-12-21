"""Which language a transcript is in, from each pack's frequent words (data, not code)."""
from __future__ import annotations

import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache

from runtime.lang import available, document, fold, risk_words
from runtime.negation import language_terms
from runtime.phrases import PhraseIndex
from runtime.progress.goals import parse_goal
from runtime.progress.navigation import navigation_languages

_FUNCTION_KEYS = ("articles", "fillers", "conjunctions")


@dataclass(frozen=True)
class _WordIndex:
    command_verbs: frozenset[str]
    common_words: frozenset[str]
    negators: PhraseIndex
    danger: frozenset[str]
    commands: frozenset[tuple[str, ...]]
    task_openings: PhraseIndex


def _tokens(phrases: list | None) -> frozenset[str]:
    """The folded word tokens of a pack's list, with multi-word entries split."""
    return frozenset(token for phrase in phrases or [] for token in re.findall(r"\w+", fold(str(phrase))))


@cache
def _index(code: str) -> _WordIndex:
    pack = document(code)
    fast = pack.get("fast") or {}
    function_words = frozenset(token for key in _FUNCTION_KEYS for token in _tokens(fast.get(key)))
    verbs = [phrase for phrases in fast.get("verbs", {}).values() for phrase in phrases]
    openings = PhraseIndex(tuple(re.findall(r"\w+", fold(phrase))) for phrase in fast.get("task_openings", ()))
    common = _tokens(pack.get("langid_words")) | _tokens(fast.get("folder_words")) | function_words

    guard = language_terms(code)
    controls = (pack.get("scroll", {}), fast.get("window_words", {}), fast.get("player_words", {}))
    actions = (phrase for group in controls for phrases in group.values() for phrase in phrases)
    commands = frozenset(tuple(re.findall(r"\w+", fold(phrase))) for phrase in actions)
    secrets = _tokens(fast.get("secret_terms")) - function_words

    negatives = PhraseIndex(tuple(re.findall(r"\w+", fold(word))) for word in guard["negators"])
    return _WordIndex(_tokens(verbs) - function_words, common | secrets | _tokens(fast.get("web_place")),
                      negatives, _tokens(guard.get("danger")) | risk_words(code),
                      commands, openings)


SystemLanguages = Callable[[], list[str]]


def _system_language_tags() -> list[str]:
    """The user's preferred system languages, in order, from the platform.

    macOS reads `NSLocale`; Windows reads the user preferred UI languages; every other platform
    has no source and returns nothing.
    """
    if sys.platform == "win32":
        from runtime.host.windows import locale
        return locale.user_preferred_languages()

    if sys.platform != "darwin":
        return []

    try:
        from Foundation import NSLocale
        return [str(tag) for tag in NSLocale.preferredLanguages()]
    except Exception:
        return []


def preferred(candidates: list[str], languages: SystemLanguages | None = None) -> str:
    """The first of the user's system languages that has a pack (a Spanish-speaking user's short
    command is far more likely Spanish than whatever sorts first).

    Args:
        candidates: The installed language codes to choose from.
        languages: Reads the system languages, injected in tests; the platform source when omitted.
    """
    for tag in (languages or _system_language_tags)():
        code = str(tag).split("-")[0].lower()
        if code in candidates:
            return code
    return candidates[0]


def _score(tokens: tuple[str, ...], index: _WordIndex) -> tuple[int, int, int]:
    """How many command verbs and how many other frequent words the transcript matches."""
    command_verbs = 0
    common_words = 0
    for token in tokens:
        if token in index.command_verbs:
            command_verbs += 1
        elif token in index.common_words:
            common_words += 1
    guarded = not index.danger.isdisjoint(tokens) and index.negators.occurs_in(tokens)
    complete = tokens in index.commands or index.task_openings.width_at(tokens, 0) > 0
    return (2 if guarded else int(complete), command_verbs, common_words)


@cache
def _goal_languages() -> dict[str, set[str]]:
    languages: dict[str, set[str]] = {}
    for code in available():
        terms = document(code).get("visible_goals", {})
        endings = (phrase for key in ("counter", "text", "list_end", "list_row") for phrase in terms.get(key, ()))
        for phrase in endings:
            first = re.findall(r"\w+", fold(phrase))[0]
            languages.setdefault(first, set()).add(code)

    return languages


def _goal_language(text: str, tokens: tuple[str, ...], candidates: list[str]) -> str | None:
    navigation = navigation_languages(text)
    if navigation and len(allowed := navigation.intersection(candidates)) == 1:
        return next(iter(allowed))

    index = _goal_languages()
    possible = {code for token in tokens[1:] for code in index.get(token, ())}
    if not possible:
        return None

    matches = [code for code in candidates if code in possible and parse_goal(text, code) is not None]
    return matches[0] if len(matches) == 1 else None


def detect(text: str, candidates: list[str] | None = None, default: str = "") -> str:
    """The candidate language the transcript is most likely in.

    Command verbs outrank the filler and article words that several languages share. Empty or
    unrecognized input keeps `default`; a tie falls back to `default` only when it is one of the
    tied candidates, and otherwise to the user's system language.

    Args:
        text: The spoken words to identify.
        candidates: The language codes to choose from; the installed packs when omitted.
        default: The language to fall back to when there is no signal.

    Returns:
        One of `candidates`, or the fallback for empty or unrecognized input.
    """
    candidate_codes = candidates or available()
    command = " ".join(fold(text).split()).strip(" .?!¡¿")
    tokens = tuple(re.findall(r"\w+", command))
    if not tokens:
        return default or preferred(candidate_codes)

    scores = {code: _score(tokens, _index(code)) for code in candidate_codes}
    best = max(scores.values())
    if best[0] < 2 and (language := _goal_language(command, tokens, candidate_codes)):
        return language
    if any(best):
        leaders = [code for code in candidate_codes if scores[code] == best]
    else:
        leaders = [code for code in candidate_codes if _index(code).negators.occurs_in(tokens)]
        if not leaders:
            return default or preferred(candidate_codes)

    if len(leaders) == 1:
        return leaders[0]

    if default in leaders:
        return default

    return preferred(leaders)
