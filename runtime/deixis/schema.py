from __future__ import annotations

from dataclasses import dataclass

from ..snapshot import Element, Snapshot
from .enums import Deed


@dataclass(frozen=True)
class TimedWord:
    tokens: tuple[str, ...]
    start_in_seconds: float
    end_in_seconds: float


@dataclass(frozen=True)
class Heard:
    words: tuple[TimedWord, ...]
    is_exact: bool


@dataclass(frozen=True)
class DeicticClause:
    deed: Deed
    tokens: tuple[str, ...]
    pointing_at: int          # index in `tokens` of the first word that points
    pointing_length: int      # how many tokens that pointing phrase has ("that one" is two)


@dataclass(frozen=True)
class Sentence:
    tokens: tuple[str, ...]
    clauses: tuple[DeicticClause, ...]


@dataclass(frozen=True)
class Span:
    start_in_seconds: float
    end_in_seconds: float


@dataclass(frozen=True)
class Window:
    word: Span
    around: Span


@dataclass(frozen=True)
class Dwelled:
    element: Element
    x: float                  # where the pointer stayed longest on it, in global points
    y: float


@dataclass(frozen=True)
class Pointed:
    lines: tuple[str, ...]
    targets: int              # how many words that point were resolved to an element
    is_exact: bool            # every word's time came from the speech model, none was estimated
    snapshot: Snapshot        # the screen the element ids belong to


@dataclass(frozen=True)
class Located:
    windows: tuple[Window, ...]
    searched_to: int
