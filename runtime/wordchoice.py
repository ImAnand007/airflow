from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from .answerlanguage import matches
from .answerevidence import words
from .lang import ROOT, fold

_ROW_KEYS = ('enter', 'return', 'delete', 'backspace')


@dataclass(frozen=True)
class WordGame:
    name: str
    length: int


@dataclass(frozen=True)
class WordRules:
    games: dict[str, int]
    windows: dict[str, str]
    start: str
    markers: str
    advice: str
    action: str
    known_words: frozenset[str]
    refused: str


@cache
def word_settings() -> dict:
    """The word game section of data/answers.yaml."""
    return yaml.safe_load(Path(ROOT, 'data', 'answers.yaml').read_text(encoding='utf-8'))['wordgame']


@cache
def rules(code: str) -> WordRules:
    """The word game rules of a language, from data/answers.yaml."""
    settings = word_settings()
    pack = settings['languages'].get(code) or next(iter(settings['languages'].values()))

    return WordRules(dict(settings['games']), dict(pack['window']), pack['start'], pack['markers'], pack['advice'],
                     pack['action'], frozenset(fold(word) for word in pack['known_words']), pack['refused'])


def find_game(text: str, code: str) -> WordGame | None:
    """The word game a request names by name, or None."""
    folded = fold(text)
    for name, length in rules(code).games.items():
        if re.search(rf'\b{re.escape(name)}\b', folded):
            return WordGame(name, length)

    return None


def find_game_in_window(window: str) -> tuple[str, WordGame] | None:
    """The word game a window shows, with the language its words are in, or None."""
    folded = fold(window)
    found: tuple[str, WordGame] | None = None
    longest = 0
    settings = word_settings()
    for code, pack in settings['languages'].items():
        for name, pattern in pack['window'].items():
            match = re.search(rf'\b(?:{pattern})\b', folded)
            if match and len(match.group(0)) > longest:
                found, longest = (code, WordGame(name, settings['games'][name])), len(match.group(0))

    return found


def game_language(window: str) -> str | None:
    """The language of the word game a window shows, or None."""
    found = find_game_in_window(window)

    return found[0] if found is not None else None


def is_word_game(text: str, code: str, window: str = '') -> bool:
    """Whether a request is about a word game, by name, generic phrase, or the window it is in."""
    return (find_game(text, code) is not None or matches(rules(code).markers, text)
            or find_game_in_window(window) is not None)


def is_advice(text: str, code: str, window: str = '') -> bool:
    """Whether a request asks a word game to recommend a word (text only, never an action)."""
    return is_word_game(text, code, window) and matches(rules(code).advice, text)


def is_action(text: str, code: str, window: str = '') -> bool:
    """Whether a request asks to play a word in a word game (a validated single word)."""
    return is_word_game(text, code, window) and not is_advice(text, code, window) and matches(rules(code).action, text)


def game_length(text: str, code: str, window: str = '') -> int | None:
    """The word length of the game a request names or a window shows, else the only game's."""
    game = find_game(text, code)
    if game is not None:
        return game.length

    shown = find_game_in_window(window)
    if shown is not None:
        return shown[1].length

    games = rules(code).games
    return next(iter(games.values())) if len(games) == 1 else None


def is_start_control(label: str, code: str) -> bool:
    """Whether a control starts a word game, never a letter button or a submit key."""
    return matches(rules(code).start, label)


def is_single_word(candidate: str, length: int) -> bool:
    """Whether a candidate is exactly one alphabetic word of that length."""
    found = words(candidate)

    return len(found) == 1 and len(found[0]) == length


def is_valid_word(candidate: str, length: int, code: str) -> bool:
    """Whether a candidate is a known single word of the game's length, never a made-up sequence."""
    return is_single_word(candidate, length) and fold(candidate.strip()) in rules(code).known_words


def is_row_key(combo: str) -> bool:
    """Whether a key combo clears or submits a word row, never a letter."""
    return fold(combo).strip() in _ROW_KEYS


def is_repeat(candidate: str, attempted: Collection[str]) -> bool:
    """Whether this guess was already tried, so entering it again would only loop."""
    return fold(candidate.strip()) in {fold(word.strip()) for word in attempted}


def refusal(code: str) -> str:
    """The localized message for a word that is not a known single word."""
    return rules(code).refused
