from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum, auto
from functools import lru_cache
from pathlib import Path

import yaml

from .lang import ROOT, available, document, fold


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


@lru_cache(maxsize=None)
def phrases(code: str) -> Phrases:
    """Load spoken phrases in one language and visible labels in all UI languages."""
    packs = _packs()
    pack = packs.get(code, {})
    close_labels = frozenset.union(*(_words(other, "close_labels") for other in packs.values()))
    play_labels = frozenset.union(*(_words(other, "play_labels") for other in packs.values()))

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
    )
