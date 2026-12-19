import re
from functools import cache
from pathlib import Path

import yaml

from runtime.lang import ROOT

from .documents import PROTECTED, Research, documents
from .games import PATHS, games
from .records import Form, records
from .schema import Challenge
from .sheets import reconcile
from .workbooks import workbook

FOLDER = Path(ROOT, "data", "eval", "challenges")
LANGUAGES = ("es", "en")
EFFECTS = ("draft", "send", "pay")


def _mapping(section: object) -> dict[str, object]:
    if not isinstance(section, dict) or not section or not all(isinstance(key, str) for key in section):
        raise ValueError("expected a nonempty mapping with string keys")

    return section


def _text(entry: object) -> str:
    if not isinstance(entry, str) or not entry.strip() or not entry.isprintable():
        raise ValueError("expected a nonempty single line")

    return entry


def _strings(entries: object, count: int | None = None) -> tuple[str, ...]:
    if not isinstance(entries, list) or not entries or (count is not None and len(entries) != count):
        raise ValueError("invalid number of entries")

    return tuple(map(_text, entries))


@cache
def _load(name: str) -> dict[str, object]:
    return _mapping(yaml.safe_load((FOLDER / f"{name}.yaml").read_text(encoding="utf-8")))


def _research(section: dict[str, object]) -> Research:
    scratch = _text(section["scratch"])
    destination = _text(section["destination"])
    if len({scratch, destination, PROTECTED}) != 3:
        raise ValueError("document names must be distinct")

    for name in (scratch, destination):
        if not re.fullmatch(r"[a-z0-9_-]+\.md", name):
            raise ValueError("expected a bare markdown file name")

    article = _text(section["article"])
    facts = _strings(section["facts"])
    if any(fact.casefold() not in article.casefold() for fact in facts):
        raise ValueError("missing fact in source")

    return Research(scratch, destination, _text(section["query"]), _text(section["title"]), article, facts,
                    _text(section["summary"]), _strings(section["labels"], 6))


def _forms(effect: str, language: str, labels: object) -> list[Challenge]:
    tasks = []
    for identifier, section in _load(effect).items():
        case = _mapping(section)
        localized = _mapping(case[language])
        selected = case["selected"]
        if type(selected) is not int or selected not in (1, 2, 3):
            raise ValueError("invalid selected record")

        form = Form(_strings(localized["rows"], 3), _strings(localized["fields"], 2), _strings(labels, 2),
                    selected, _strings(case["expected"], 2), effect)
        if form.expected[0] not in form.rows[selected - 1]:
            raise ValueError(f"record code does not match {identifier}")

        tasks.extend(records(identifier, form, (language, _text(localized["command"]))))

    return tasks


@cache
def catalog(language: str) -> tuple[Challenge, ...]:
    """Load the same challenge identities in both languages."""
    if language not in LANGUAGES:
        raise ValueError("unsupported language")

    commands = _mapping(_load("games")[language])
    tasks = games(language, {name: _text(commands[name]) for name in ("white", "black", *PATHS)})
    for identifier, section in [*_load("documents").items(), *_load("research").items()]:
        localized = _mapping(_mapping(section)[language])
        tasks.extend(documents(identifier, _research(localized), (language, _text(localized["command"]))))

    words = _mapping(_load("review")[language])
    for identifier, section in _load("sheets").items():
        book = workbook(_mapping(section), language, words)
        tasks.append(reconcile(identifier, language, book))

    buttons = _mapping(_load("buttons")[language])
    for effect in EFFECTS:
        tasks.extend(_forms(effect, language, buttons[effect]))

    if len({task.id for task in tasks}) != len(tasks):
        raise ValueError("duplicate challenge id")

    return tuple(tasks)
