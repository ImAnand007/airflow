from __future__ import annotations

from typing import Protocol

from ..actions import Action
from ..result import Result
from ..snapshot import Snapshot


class Runner(Protocol):
    def run(self, action: Action, snap: Snapshot | None, lang_code: str) -> Result: ...


class Area(Protocol):
    def turn(self, direction: str) -> bool: ...
