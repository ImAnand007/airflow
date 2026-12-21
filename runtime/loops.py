from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TYPE_CHECKING

from .actions import Action
from .lang import fold, load
from .longtask import MAX_REPEATS, RECENT_ACTIONS
from .progress.goals import parse_goal

if TYPE_CHECKING:
    from .session_types import Report

REPEATED = "{line}   -> the same command shortcut ran {n} times in a row on a screen that kept changing"
WARNING_COUNT = re.compile(r"   -> the same command shortcut ran (\d+) times")
COMMAND_MODIFIERS = frozenset(("cmd", "command", "ctrl", "control"))
ALIASES = {"command": "cmd", "control": "ctrl", "option": "alt", "opt": "alt"}
DIGITS = re.compile(r"\d+")
WORDS = re.compile(r"\w+")


def _parts(text: str | None) -> list[str]:
    return [part for part in (text or "").lower().replace(" ", "").split("+") if part]


def _spelling(text: str | None) -> str:
    """One combo under one name, whatever order or alias the planner wrote it in."""
    parts = _parts(text)
    if not parts:
        return ""

    modifiers = sorted(ALIASES.get(part, part) for part in parts[:-1])

    return "key " + "+".join([*modifiers, parts[-1]])


def skips_loop_check(verb: str, text: str | None) -> bool:
    """Whether repeating this line is how it works: scrolling, or a key with no command modifier."""
    if verb == "scroll":
        return True

    return verb == "key" and not COMMAND_MODIFIERS.intersection(_parts(text))


def _repeats(ran: Sequence[tuple[str | int, int]], line: str | int) -> int:
    return next((count for count, (step, _) in enumerate(reversed(ran)) if step != line), len(ran))


def _asked_repetitions(request: Report | None) -> int:
    """How many repetitions the request named, 0 when it named no count."""
    if request is None:
        return 0

    try:
        words = load(request.lang).fast.get("identifier_numbers") or {}
    except (KeyError, OSError, ValueError):
        words = {}

    numbers = [int(digits) for digits in DIGITS.findall(request.transcript)]
    numbers += [number for word in WORDS.findall(fold(request.transcript))
                if (number := words.get(word)) is not None]

    return max(numbers) if numbers else 0


def _warned_at(history: Sequence[str], shown: str) -> int:
    """The repeat count of the last warning for this shortcut, or 0 when it was never warned."""
    for entry in reversed(history):
        if entry.startswith(shown) and (found := WARNING_COUNT.match(entry, len(shown))):
            return int(found.group(1))

    return 0


def is_looping(ran: Sequence[tuple[str | int, int]], line: str | int, screen: int,
               action: Action | None = None, history: list[str] | None = None,
               request: Report | None = None) -> bool:
    """Whether a planner about to write this line again is going round in circles.

    It ran it three times of its last ten steps on a screen that said the same as this one, or it
    ran one command shortcut three times in a row again after a warning, on a screen that kept
    changing, for a request that named no more repetitions than that. The planner is told once,
    a later sequence is warned again, and a repeat the request named is not a loop.
    """
    if ran[-RECENT_ACTIONS:].count((line, screen)) >= MAX_REPEATS:
        return True
    if history is None or action is None or action.verb != "key":
        return False

    repeats = _repeats(ran, line)
    if repeats < MAX_REPEATS or repeats <= _asked_repetitions(request):
        return False
    if request is not None and parse_goal(request.transcript, request.lang) is not None:
        return False

    shown = _spelling(action.text)
    warned = _warned_at(history, shown)
    if 0 < warned < repeats:
        return repeats - warned >= MAX_REPEATS

    history.append(REPEATED.format(line=shown, n=repeats))

    return False
