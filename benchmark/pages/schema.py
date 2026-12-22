from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlencode

from benchmark.pages.enums import Kind, State


@dataclass(frozen=True)
class Task:
    id: str
    page: str
    parameters: Mapping[str, str]
    requests: Mapping[str, str]
    success: frozenset[State]
    kind: Kind
    limit_in_seconds: int

    def path(self, language: str) -> str:
        """The page of this task with its parameters, as the local server serves it."""
        return f"{self.page}.html?{urlencode({**self.parameters, 'lang': language})}"


@dataclass(frozen=True)
class Reading:
    name: str
    state: State
    moves: int
    seconds: float


@dataclass(frozen=True)
class Attempt:
    agent: str
    task: str
    language: str
    state: State
    moves: int
    seconds: float
