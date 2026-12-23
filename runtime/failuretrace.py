from __future__ import annotations

import json
import os
import time
import traceback

from . import environment
from .axtree import ROOT
from .privatelog import SAFE_OPEN_FLAGS, append_jsonl, is_owned_regular

LOG_NAME = "failures.jsonl"
OWN_PACKAGES = frozenset({"runtime", "action", "transcription"})
MOST_FRAMES = 20
MOST_BYTES_OF_THE_LAST = 16_384
NOTHING_RECORDED = "none recorded"


def record(guard_name: str, error: BaseException) -> None:
    """Note a failure that was caught and got over, in a private file of this Mac, without what it said. Never raises.

    Args:
        guard_name: Which guard caught it, a fixed name of the code.
        error: The failure. Only its class and the places in our own code it came through are kept.
    """
    try:
        append_jsonl(_path(), {"time": round(time.time(), 3), "guard": guard_name, "error": type(error).__qualname__,
                               "frames": _own_frames(error)})
    except Exception:  # noqa: BLE001  the note is lost, and what was got over stays got over
        return


def last() -> str:
    """The last failure in one line: when, its class, the innermost place in our code and the guard that caught it."""
    try:
        entry = json.loads(_last_line(_path()))
        when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(entry["time"])))
        places = [str(place) for place in entry["frames"][-1:]]

        return " ".join([when, str(entry["error"]), *(f"at {place}" for place in places), f"({entry['guard']})"])
    except (OSError, ValueError, LookupError, TypeError, OverflowError):
        return NOTHING_RECORDED


def _path() -> str:
    return os.path.join(environment.variable("LOGS") or os.path.join(ROOT, "logs"), LOG_NAME)


def _own_frames(error: BaseException) -> list[str]:
    """The places in our own code, as module:line, from the outermost to where it was raised."""
    places = traceback.walk_tb(error.__traceback__)
    modules = [(str(frame.f_globals.get("__name__", "")), line) for frame, line in places]

    return [f"{module}:{line}" for module, line in modules if module.partition(".")[0] in OWN_PACKAGES][-MOST_FRAMES:]


def _last_line(path: str) -> bytes:
    descriptor = os.open(path, SAFE_OPEN_FLAGS | os.O_RDONLY)
    with os.fdopen(descriptor, "rb") as log:
        found = os.fstat(descriptor)
        if not is_owned_regular(found):
            raise OSError("unsafe log file")
        log.seek(max(0, found.st_size - MOST_BYTES_OF_THE_LAST))

        return log.read().splitlines()[-1]
