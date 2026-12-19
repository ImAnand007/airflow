from __future__ import annotations

import os
from dataclasses import dataclass

import yaml

from .lessons import FAILURE_CODES, LANGUAGES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES_PATH = os.path.join(ROOT, "data", "lessons.yaml")


@dataclass(frozen=True)
class Template:
    code: str
    say: dict[str, str]
    start: tuple[str, ...]
    expect: tuple[dict[str, object], ...]
    max_seconds: float
    tags: tuple[str, ...]


def _valid_template(code: str, raw: object) -> Template:
    if not isinstance(raw, dict):
        raise ValueError(f"lesson template {code!r} is not a mapping")
    say = raw.get("say")
    if not isinstance(say, dict) or any(not str(say.get(language) or "").strip() for language in LANGUAGES):
        raise ValueError(f"lesson template {code!r} needs a say for {', '.join(LANGUAGES)}")
    start = raw.get("start") or []
    if not isinstance(start, list) or not all(isinstance(line, str) for line in start):
        raise ValueError(f"lesson template {code!r} start must be a list of action lines")
    expect = raw.get("expect")
    if not isinstance(expect, list) or not expect or not all(isinstance(check, dict) and check for check in expect):
        raise ValueError(f"lesson template {code!r} needs a non-empty expect of checks")
    max_seconds = raw.get("max_seconds")
    if isinstance(max_seconds, bool) or not isinstance(max_seconds, (int, float)) or max_seconds <= 0:
        raise ValueError(f"lesson template {code!r} needs a positive max_seconds")
    tags = raw.get("tags") or []
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        raise ValueError(f"lesson template {code!r} tags must be a list of words")

    return Template(code=code, say={language: str(say[language]) for language in LANGUAGES}, start=tuple(start),
                    expect=tuple(dict(check) for check in expect), max_seconds=float(max_seconds),
                    tags=tuple(tags))


def load_templates(path: str | None = None) -> dict[str, Template]:
    """Every synthetic regression template, keyed by failure code.

    Args:
        path: The template file; `data/lessons.yaml` when None.

    Returns:
        One template per allowlisted failure code.

    Raises:
        ValueError: A template is missing or malformed.
    """
    with open(path or TEMPLATES_PATH, encoding="utf-8") as file:
        raw = yaml.safe_load(file) or {}
    section = raw.get("templates") if isinstance(raw, dict) else None
    if not isinstance(section, dict):
        raise ValueError("data/lessons.yaml has no templates mapping")
    found = {code: _valid_template(code, section[code]) for code in FAILURE_CODES if code in section}
    missing = [code for code in FAILURE_CODES if code not in found]
    if missing:
        raise ValueError(f"data/lessons.yaml has no template for {', '.join(missing)}")

    return found
