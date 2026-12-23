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


def _canonical_combo(text: str | None) -> str:
    parts = _parts(text)
    if not parts:
        return ""

    modifiers = sorted(ALIASES.get(part, part) for part in parts[:-1])

    return "+".join([*modifiers, parts[-1]])


def _spelling(text: str | None) -> str:
    """One combo under one name, whatever order or alias the planner wrote it in."""
    combo = _canonical_combo(text)

    return f"key {combo}" if combo else ""


def skips_loop_check(verb: str, text: str | None) -> bool:
    """Whether repeating this line is how it works: scrolling, or a key with no command modifier."""
    if verb == "scroll":
        return True

    return verb == "key" and not COMMAND_MODIFIERS.intersection(_parts(text))


def repeats_in_a_row(ran: Sequence[tuple[str | int, int]], line: str | int) -> int:
    """How many of the last steps are this one, with no other between them."""
    return next((count for count, (step, _) in enumerate(reversed(ran)) if step != line), len(ran))


def _count_number(token: str, words: dict[str, int]) -> int | None:
    if DIGITS.fullmatch(token):
        return int(token)

    return words.get(token)


def _mapped_units(fast: dict[str, object], combo: str) -> frozenset[str]:
    mapping = fast.get("repeat_count_keys")
    if not isinstance(mapping, dict):
        return frozenset()

    for name, units in mapping.items():
        if _canonical_combo(str(name)) == combo and isinstance(units, list):
            return frozenset(fold(str(unit)) for unit in units)

    return frozenset()


def requested_key_repetitions(action: Action | None, request: Report | None) -> int:
    """How many repetitions the request named for this exact command shortcut, or 0."""
    if action is None or action.verb != "key" or request is None:
        return 0
    if parse_goal(request.transcript, request.lang) is not None:
        return 0

    try:
        fast = load(request.lang).fast
    except (KeyError, OSError, ValueError):
        return 0

    units = _mapped_units(fast, _canonical_combo(action.text))
    if not units:
        return 0

    words = fast.get("identifier_numbers") or {}
    tokens = WORDS.findall(fold(request.transcript))
    counts = [number for token, following in zip(tokens, tokens[1:])
              if following in units and (number := _count_number(token, words)) is not None]

    return max(counts, default=0)


def counted_times(action: Action, request: Report | None) -> int:
    """How many attempts a line stands for: all its times for a shortcut the request counts, one for any other."""
    return action.times if action.times > 1 and requested_key_repetitions(action, request) else 1


def _warned_at(history: Sequence[str], shown: str) -> int:
    """The repeat count of the last warning for this shortcut, or 0 when it was never warned."""
    for entry in reversed(history):
        if entry.startswith(shown) and (found := WARNING_COUNT.match(entry, len(shown))):
            return int(found.group(1))

    return 0


def _completed_named_run(ran: Sequence[tuple[str | int, int]], line: str | int, asked: int) -> bool:
    trailing = repeats_in_a_row(ran, line)
    count = 0
    for step, _ in ran[:len(ran) - trailing]:
        count = count + 1 if step == line else 0
        if count >= asked:
            return True

    return False


def _named_count_ended(ran: Sequence[tuple[str | int, int]], line: str | int,
                       action: Action | None, request: Report | None) -> bool | None:
    asked = requested_key_repetitions(action, request)
    if asked <= 0:
        return None
    if _completed_named_run(ran, line, asked):
        return None

    repeats = repeats_in_a_row(ran, line)
    if repeats >= asked:
        return True
    if sum(1 for step, _ in ran if step == line) >= asked:
        return None

    return False


def is_looping(ran: Sequence[tuple[str | int, int]], line: str | int, screen: int,
               action: Action | None = None, history: list[str] | None = None,
               request: Report | None = None) -> bool:
    """Whether a planner about to write this line again is going round in circles.

    It ran it three times of its last ten steps on a screen that said the same as this one, or it
    ran one command shortcut three times in a row again after a warning, on a screen that kept
    changing. An explicitly matched key repeat is allowed up to its named count and stops on
    the next one. A named repeating goal keeps its own completion check.
    """
    if (count_ended := _named_count_ended(ran, line, action, request)) is not None:
        return count_ended
    if ran[-RECENT_ACTIONS:].count((line, screen)) >= MAX_REPEATS:
        return True
    if history is None or action is None or action.verb != "key":
        return False

    repeats = repeats_in_a_row(ran, line)
    if repeats < MAX_REPEATS:
        return False
    if request is not None and parse_goal(request.transcript, request.lang) is not None:
        return False

    shown = _spelling(action.text)
    warned = _warned_at(history, shown)
    if 0 < warned < repeats:
        return repeats - warned >= MAX_REPEATS

    history.append(REPEATED.format(line=shown, n=repeats))

    return False
