from __future__ import annotations

from enum import Enum


class CommandKind(str, Enum):
    REMEMBER = "remember"
    EDIT = "edit"
    ASK = "ask"
    FORGET = "forget"
    CLEAR = "clear"
