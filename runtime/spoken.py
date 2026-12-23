from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum, auto
from functools import lru_cache
from pathlib import Path

import yaml

from .lang import ROOT, available, document, fold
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
    is_from_start: bool = False         # MEDIA only: played again from its beginning, which a play button does not do
    is_described: bool = False          # MEDIA only: told apart by where it is or how it looks ("the one on the right")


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
    activity_nouns: PhraseIndex = field(default_factory=PhraseIndex)
    activity_lookups: frozenset[str] = frozenset()
    activity_puts: frozenset[str] = frozenset()
    activity_references: frozenset[str] = frozenset()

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


@dataclass(frozen=True)
class RoutingWords:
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


@dataclass(frozen=True)
class ActivityWords:
    words: PhraseIndex
    verbs: PhraseIndex
    nouns: PhraseIndex
    lookups: frozenset[str]
    puts: frozenset[str]
    references: frozenset[str]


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


def _pattern(section: object, key: str) -> re.Pattern[str]:
    if not isinstance(section, dict) or not isinstance(section.get(key, "(?!)"), str):
        raise ValueError(f"invalid routing pattern for {key}")
    return re.compile(section.get(key, "(?!)"))


@lru_cache(maxsize=1)
def _bundled() -> dict:
    """Read the routing words the two full languages keep in their own data file, once."""
    with (Path(ROOT) / "data" / "routing.yaml").open(encoding="utf-8") as stream:
        return _section(yaml.safe_load(stream))


@lru_cache(maxsize=None)
def _routing_words(code: str) -> RoutingWords:
    """The routing words of one language, read and validated at this boundary alone."""
    raw = _section(_bundled().get(code)) or _section(document(code).get("routing"))

    return RoutingWords(
        _phrases(raw, "polite"),
        _phrases(raw, "press"),
        _phrases(raw, "press_with_button"),
        _words(raw, "button"),
        _words(raw, "close"),
        _words(raw, "close_labels"),
        _words(raw, "play"),
        _words(raw, "play_labels"),
        _words(raw, "same"),
        _words(raw, "fullscreen"),
        _pattern(raw, "interactive"),
    )


@lru_cache(maxsize=None)
def _activity_words(code: str) -> ActivityWords:
    """The activity words of one language, read and validated at this boundary alone."""
    activity = _section(document(code).get("activity"))
    references = _section(_section(document(code).get("fast")).get("deixis"))

    return ActivityWords(
        _activity_index(activity),
        _activity_index(activity, "verbs"),
        _activity_index(activity, "nouns"),
        _folded_words(activity, "lookups"),
        _folded_words(activity, "puts"),
        _folded_words(references, "words", "carried"),
    )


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


def _folded_words(section: dict, *keys: str) -> frozenset[str]:
    """Every listed word under these keys, folded, in one language."""
    return frozenset(fold(str(word)) for key in keys for word in _listed_words(section, key))


@lru_cache(maxsize=None)
def phrases(code: str) -> Phrases:
    """Load spoken phrases in one language and visible labels in all UI languages."""
    words = _routing_words(code)
    activity = _activity_words(code)
    close_labels = frozenset.union(*(_routing_words(other).close_labels for other in available()))
    play_labels = frozenset.union(*(_routing_words(other).play_labels for other in available()))

    return Phrases(
        words.polite,
        words.press,
        words.press_with_button,
        words.button,
        words.close,
        close_labels,
        words.play,
        play_labels,
        words.same,
        words.fullscreen,
        words.interactive,
        activity.words,
        activity.verbs,
        activity.nouns,
        activity.lookups,
        activity.puts,
        activity.references,
    )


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
