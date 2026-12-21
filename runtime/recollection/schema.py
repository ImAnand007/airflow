from __future__ import annotations

from dataclasses import dataclass

from .enums import CommandKind


@dataclass(frozen=True)
class Command:
    kind: CommandKind
    key: str = ""
    value: str = ""
