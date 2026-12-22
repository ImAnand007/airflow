from __future__ import annotations

import os
from collections.abc import Callable
from functools import lru_cache
from typing import TextIO

from .axtree import ROOT

LOOK_LINE = "look "
PICTURE_LINES = (LOOK_LINE, "- Every turn pictures ", "- For unnamed targets, act at a picture point")


@lru_cache(maxsize=8)
def _read_prompt_file(path: str, signature: tuple[int, int, int],
                      read_file: Callable[..., TextIO] = open) -> str:
    with read_file(path, encoding="utf-8") as prompt_file:
        return prompt_file.read().strip()


def system_prompt(*, allow_picture: bool = True) -> str:
    """The planner's instructions, without the lines about pictures when none is sent."""
    info = os.stat(path := os.path.join(ROOT, "data", "prompts", "planner.txt"))
    text = _read_prompt_file(path, (info.st_ino, info.st_mtime_ns, info.st_size))
    from . import look
    if allow_picture and look.is_enabled():
        return text
    return "\n".join(line for line in text.split("\n") if not line.startswith(PICTURE_LINES))
