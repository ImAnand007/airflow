from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from . import environment

ON = ("1", "true", "yes", "on")
OFF = ("0", "false", "no", "off")
SETTING = "lessons"
LANGUAGES = ("es", "en")
FAILURE_CODES = ("action_failed", "action_refused", "action_stale", "command_error", "nothing_done")
STALE = "stale"
FAILED = "failed"


class FailureReport(Protocol):
    lang: str
    error: str
    refused: bool
    actions: list
    answer: str
    private: bool


@dataclass(frozen=True)
class Failure:
    code: str
    lang: str


@dataclass(frozen=True)
class Lesson:
    id: str
    code: str
    lang: str
    made: str


def classify(report: FailureReport) -> str | None:
    """The allowlisted code of what went wrong, or None when the command did not fail.

    A refusal is read before the error it also sets: a gate refusal ends the command with both, and
    the refusal is the lesson. Only the code is read from the report; nothing the command said or
    saw is kept.

    Args:
        report: A finished command's report.

    Returns:
        One of `FAILURE_CODES`, or None.
    """
    if report.refused:
        return "action_refused"

    if report.error:
        return "command_error"

    statuses = {str(entry.get("status") or "") for entry in report.actions if isinstance(entry, dict)}
    if STALE in statuses:
        return "action_stale"
    if FAILED in statuses:
        return "action_failed"
    if not report.actions and not report.answer:
        return "nothing_done"

    return None


def failure_of(report: FailureReport) -> Failure | None:
    """The failure a finished command describes, or None when it succeeded."""
    code = classify(report)

    return Failure(code=code, lang=report.lang) if code is not None else None


def lesson_from_failure(failure: Failure, now: datetime) -> Lesson | None:
    """A synthetic lesson for a failure, or None when its code is not allowlisted.

    Args:
        failure: The failure code and the language it happened in.
        now: The time the lesson is made.

    Returns:
        The lesson, holding the code, the language and the date only.
    """
    if failure.code not in FAILURE_CODES:
        return None

    stamp = now.strftime("%Y%m%dT%H%M%S")

    return Lesson(id=f"lesson-{failure.code}-{failure.lang}-{stamp}", code=failure.code,
                  lang=failure.lang, made=now.date().isoformat())


def _settings_choice(path: str | None) -> bool | None:
    from .activation import settings_path
    try:
        with open(path or settings_path(), encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError):
        return None
    value = data.get(SETTING) if isinstance(data, dict) else None

    return value if isinstance(value, bool) else None


def enabled(environ=None, path: str | None = None) -> bool:
    """Whether the user turned lessons on: `FREEFALL_LESSONS`, else the setting, else off."""
    env = os.environ if environ is None else environ
    said = (environment.variable("LESSONS", env) or "").strip().lower()
    if said in ON:
        return True
    if said in OFF:
        return False

    return _settings_choice(path) is True


def choose(value: bool, path: str | None = None) -> None:
    """Keep the user's choice in the settings file, leaving every other key as it is."""
    from .activation import settings_path
    target = path or settings_path()
    try:
        with open(target, encoding="utf-8") as file:
            data = json.load(file)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data[SETTING] = bool(value)
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    temporary = target + ".tmp"
    with open(temporary, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(temporary, target)
