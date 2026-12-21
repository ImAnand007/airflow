from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum, auto
from functools import lru_cache
from pathlib import Path

import yaml

from .lang import ROOT, available, document, fallbacks, fold
from .phrases import PhraseIndex


class Target(Enum):
    NAMED = auto()
    CLOSE = auto()
    PLAY = auto()
    PREVIOUS = auto()
    MEDIA = auto()
    TOPIC = auto()
    STATUS = auto()


@dataclass(frozen=True)
class Request:
    target: Target
    labels: frozenset[str]


@dataclass(frozen=True)
class Phrases:
    polite: tuple[tuple[str, ...], ...]
    press: tuple[tuple[str, ...], ...]
    press_with_button: tuple[tuple[str, ...], ...]
    button: frozenset[str]
    close: frozenset[str]
    close_labels: frozenset[str]
    play: frozenset[str]
    play_labels: frozenset[str]
    same: frozenset[str]
    fullscreen: frozenset[str]
    interactive: re.Pattern[str]
    activity: PhraseIndex = field(default_factory=PhraseIndex)
    activity_verbs: PhraseIndex = field(default_factory=PhraseIndex)

    def is_interactive(self, command: str) -> bool:
        """Recognize a request to interact with the current screen."""
        words = " ".join(re.findall(r"\w+", fold(command)))

        return bool(self.interactive.fullmatch(words))

    def request(self, words: tuple[str, ...]) -> Request | None:
        """Resolve an explicit button name, leaving longer requests to the ordinary rules."""
        words = self._without_polite(words)
        verb = self._press_verb(words)
        subject = words[len(verb):]
        if verb and " ".join(subject) in self.same:
            return Request(Target.PREVIOUS, frozenset())

        if subject and subject[0] in self.button:
            subject = subject[1:]
        if subject and subject[-1] in self.button:
            subject = subject[:-1]

        name = " ".join(subject)
        if name in self.play:
            return Request(Target.PLAY, self.play_labels)
        if name in self.close and (verb or len(subject) > 1):
            return Request(Target.CLOSE, self.close_labels)
        if not verb or not name:
            return None
        return Request(Target.NAMED, frozenset({name}))

    def press_prefix(self, words: tuple[str, ...]) -> tuple[str, ...]:
        """The longest press verb opening these words, including one that needs a button noun."""
        prefixes = [prefix for prefix in (*self.press, *self.press_with_button) if words[:len(prefix)] == prefix]
        return max(prefixes, key=len, default=())

    def _without_polite(self, words: tuple[str, ...]) -> tuple[str, ...]:
        while words:
            phrase = next((prefix for prefix in self.polite if words[:len(prefix)] == prefix), ())
            if not phrase:
                break
            words = words[len(phrase):]

        return words

    def _press_verb(self, words: tuple[str, ...]) -> tuple[str, ...]:
        explicit = next((prefix for prefix in self.press if words[:len(prefix)] == prefix), ())
        if explicit:
            return explicit

        for prefix in self.press_with_button:
            rest = words[len(prefix):]
            if words[:len(prefix)] == prefix and self._has_button_evidence(rest):
                return prefix

        return ()

    def _has_button_evidence(self, rest: tuple[str, ...]) -> bool:
        return bool(rest) and (rest[0] in self.button or rest[-1] in self.button)


def _words(section: object, key: str) -> frozenset[str]:
    if not isinstance(section, dict):
        raise ValueError("a routing pack must contain word lists")
    phrases = section.get(key, [])
    if not isinstance(phrases, list) or not all(isinstance(word, str) and word.strip() for word in phrases):
        raise ValueError(f"invalid routing phrases for {key}")
    return frozenset(fold(word) for word in phrases)


def _phrases(section: object, key: str) -> tuple[tuple[str, ...], ...]:
    phrases = (tuple(word.split()) for word in _words(section, key))
    return tuple(sorted(phrases, key=len, reverse=True))


@lru_cache(maxsize=1)
def _packs() -> dict[str, dict]:
    with (Path(ROOT) / "data" / "routing.yaml").open(encoding="utf-8") as stream:
        bundled = yaml.safe_load(stream)

    return {code: bundled.get(code) or document(code).get("routing", {}) for code in available()}


def _section(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _listed_words(activity: dict, key: str) -> list:
    listed = activity.get(key)
    return listed if isinstance(listed, list) else []


def _activity_index(activity: dict, key: str = "") -> PhraseIndex:
    """The activity words of one language: every list, or the one under `key`."""
    keys = (key,) if key else ("words", "verbs", "nouns")
    listed = [word for name in keys for word in _listed_words(activity, name)]
    return PhraseIndex(_phrases({"words": listed}, "words"))


@lru_cache(maxsize=None)
def phrases(code: str) -> Phrases:
    """Load spoken phrases in one language and visible labels in all UI languages."""
    packs = _packs()
    pack = packs.get(code, {})
    close_labels = frozenset.union(*(_words(other, "close_labels") for other in packs.values()))
    play_labels = frozenset.union(*(_words(other, "play_labels") for other in packs.values()))
    activity = _section(document(code).get("activity"))

    return Phrases(
        _phrases(pack, "polite"),
        _phrases(pack, "press"),
        _phrases(pack, "press_with_button"),
        _words(pack, "button"),
        _words(pack, "close"),
        close_labels,
        _words(pack, "play"),
        play_labels,
        _words(pack, "same"),
        _words(pack, "fullscreen"),
        re.compile(pack.get("interactive", "(?!)")),
        _activity_index(activity),
        _activity_index(activity, "verbs"),
    )


@lru_cache(maxsize=256)
def activity_like(text: str, code: str) -> bool:
    """Whether the words name an open-ended activity rather than one command on one control."""
    languages = (code, *(other for other in fallbacks() if other != code))
    return any(_activity_in(text, other) for other in languages)


def _activity_in(text: str, code: str) -> bool:
    """Whether these words name an open-ended activity in one language."""
    words = tuple(fold(word) for word in re.findall(r"\w+", text))
    spoken = phrases(code)
    if not words or spoken.request(words) is not None:
        return False
    if _open_verbs(code).intersection(words) or words[0] in _search_verbs(code):
        return False
    return spoken.activity.occurs_in(words)


def activity_message(code: str) -> str:
    """What to tell the user when an open-ended activity needs the planner and it is off."""
    section = document(code).get("activity") or {}
    return str(section.get("needs_planner") or "") if isinstance(section, dict) else ""


@lru_cache(maxsize=None)
def _open_verbs(code: str) -> frozenset[str]:
    """The verbs that open a named app, page or folder in one language."""
    fast = document(code).get("fast") or {}
    return frozenset(fold(str(word)) for word in fast.get("open_actions") or [])


@lru_cache(maxsize=None)
def _search_verbs(code: str) -> frozenset[str]:
    """The single words that search for a named thing in one language."""
    fast = document(code).get("fast") or {}
    verbs = fast.get("verbs") or {}
    return frozenset(fold(str(word)) for word in verbs.get("search") or [] if " " not in str(word))


def _fast(code: str) -> dict:
    return _section(document(code).get("fast"))


@lru_cache(maxsize=None)
def _joiners(code: str) -> PhraseIndex:
    """The conjunction and sequence phrases that join two parts of a request."""
    return PhraseIndex(_phrases(_fast(code), "conjunctions"))


@lru_cache(maxsize=None)
def _open_index(code: str) -> PhraseIndex:
    """The verbs that open a named app, page or folder."""
    return PhraseIndex(_phrases(_fast(code), "open_actions"))


@lru_cache(maxsize=None)
def _filler_index(code: str) -> PhraseIndex:
    """The polite or discourse phrases that carry no action."""
    return PhraseIndex(_phrases(_fast(code), "fillers"))


def split_open_and_activity(text: str, code: str) -> tuple[str, str] | None:
    """Split a request that opens something and then starts an activity (an app is opened, then something is done in it).

    Args:
        text: The whole request as it was spoken.
        code: The language of the request.

    Returns:
        The opening request and the activity that follows it, or None when the request is not a
        plain open joined to an activity verb of the language.
    """
    for opening, activity in _split_after_joiners(text, code):
        if _opens_something(opening, code) and _carries_activity_verb(activity, code) \
                and activity_like(activity, code):
            return _tidy(opening), _tidy(activity)

    return None


def _split_after_joiners(text: str, code: str) -> list[tuple[str, str]]:
    """Every (opening, activity) pair a conjunction or a pause in the request allows."""
    tokens = list(re.finditer(r"\w+", text))
    folded = [fold(token.group(0)) for token in tokens]
    joiners = _joiners(code)
    splits: list[tuple[str, str]] = []
    index = 0
    while index < len(folded):
        width = joiners.width_at(folded, index) if index else 0
        if width and index + width < len(folded):
            splits.append((text[:tokens[index].start()], text[tokens[index + width - 1].end():]))
            index += width
            continue
        if index and _has_pause(text, tokens[index - 1].end(), tokens[index].start()):
            splits.append((text[:tokens[index - 1].end()], text[tokens[index].start():]))
        index += 1

    return splits


def _opens_something(opening: str, code: str) -> bool:
    """Whether these words are one plain request to open something, with nothing else."""
    words = tuple(fold(word) for word in re.findall(r"\w+", opening))
    start = _skip_fillers(words, code)
    width = _open_index(code).width_at(words, start)
    return bool(width) and start + width < len(words) and not _joiners(code).occurs_in(words)


def _skip_fillers(words: tuple[str, ...], code: str) -> int:
    fillers = _filler_index(code)
    position = 0
    while (width := fillers.width_at(words, position)):
        position += width

    return position


def _carries_activity_verb(text: str, code: str) -> bool:
    """Whether these words carry one of the language's activity verbs."""
    words = tuple(fold(word) for word in re.findall(r"\w+", text))
    return bool(words) and phrases(code).activity_verbs.occurs_in(words)


def _has_pause(text: str, start: int, end: int) -> bool:
    return bool(re.search(r"[.,;!?]", text[start:end]))


def _tidy(text: str) -> str:
    return text.strip(" ,.;:¿¡")
