from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum, auto
from functools import lru_cache
from pathlib import Path

import yaml

from .lang import ROOT, fold


class Target(Enum):
    NAMED = auto()
    CLOSE = auto()
    PLAY = auto()
    PREVIOUS = auto()


@dataclass(frozen=True)
class Request:
    target: Target
    labels: frozenset[str]


@dataclass(frozen=True)
class Phrases:
    press: tuple[tuple[str, ...], ...]
    button: frozenset[str]
    close: frozenset[str]
    close_labels: frozenset[str]
    play: frozenset[str]
    play_labels: frozenset[str]
    same: frozenset[str]
    fullscreen: frozenset[str]
    game: re.Pattern[str]

    def is_game(self, command: str) -> bool:
        """Distinguish a whole game from playing a video about it."""
        words = " ".join(re.findall(r"\w+", fold(command)))

        return bool(self.game.fullmatch(words))

    def request(self, words: tuple[str, ...]) -> Request | None:
        """Resolve an explicit button name, leaving longer requests to the ordinary rules."""
        verb = next((prefix for prefix in self.press if words[:len(prefix)] == prefix), ())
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


def _words(section: object, key: str) -> frozenset[str]:
    if not isinstance(section, dict):
        raise ValueError("a routing pack must contain word lists")
    phrases = section.get(key, [])
    if not isinstance(phrases, list) or not all(isinstance(word, str) and word.strip() for word in phrases):
        raise ValueError(f"invalid routing phrases for {key}")
    return frozenset(fold(word) for word in phrases)


@lru_cache(maxsize=None)
def phrases(code: str) -> Phrases:
    """Load spoken phrases in one language and visible labels in all UI languages."""
    with (Path(ROOT) / "data" / "routing.yaml").open(encoding="utf-8") as stream:
        packs = yaml.safe_load(stream)

    pack = packs.get(code, {})
    press = (tuple(phrase.split()) for phrase in _words(pack, "press"))
    close_labels = frozenset.union(*(_words(other, "close_labels") for other in packs.values()))
    play_labels = frozenset.union(*(_words(other, "play_labels") for other in packs.values()))

    return Phrases(
        tuple(sorted(press, key=len, reverse=True)),
        _words(pack, "button"),
        _words(pack, "close"),
        close_labels,
        _words(pack, "play"),
        play_labels,
        _words(pack, "same"),
        _words(pack, "fullscreen"),
        re.compile(pack.get("game", "(?!)")),
    )
