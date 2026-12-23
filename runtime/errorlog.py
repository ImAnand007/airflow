from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path
from traceback import extract_tb

from . import environment
from .privatelog import append_jsonl

LOG_NAME = "errors.jsonl"
ROOT = Path(__file__).resolve().parents[1]
FULL = "full"


def write_down(part: str, error: BaseException) -> None:
    """Keep an error this Mac went on after in the private log, with where in the code it came from.

    The message of an error may quote the screen, so it is kept only where the owner asked for the words.

    Args:
        part: What was being done.
        error: What it raised.
    """
    folder = environment.variable("LOGS") or str(ROOT / "logs")
    row: dict[str, object] = {"time": round(time.time(), 3), "part": part, "error": type(error).__name__,
                              "where": [_place(frame.filename, frame.lineno, frame.name)
                                        for frame in extract_tb(error.__traceback__)]}
    if environment.variable("LOG") == FULL:
        row["message"] = str(error)

    append_jsonl(os.path.join(folder, LOG_NAME), row)


def _place(path: str, line: int | None, function: str) -> str:
    source = Path(path)
    shown = source.relative_to(ROOT) if source.is_relative_to(ROOT) else Path(source.name)

    return f"{shown.as_posix()}:{line} {function}"


def attempt(part: str, call: Callable[[], object]) -> None:
    """Do something that a request can end well without, and write down why when it cannot be done."""
    try:
        call()
    except Exception as error:  # noqa: BLE001 - it is no reason to lose what the request did
        write_down(part, error)
