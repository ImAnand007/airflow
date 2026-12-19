from __future__ import annotations

from enum import StrEnum


class Deed(StrEnum):
    OPEN = "open"
    PRESS = "press"
    COPY = "copy"
    PASTE = "paste"
    DELETE = "delete"
    NAME = "name"
