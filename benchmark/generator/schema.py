from __future__ import annotations

import re
from dataclasses import dataclass
from string import Formatter
from urllib.parse import urlsplit

LANGUAGE_CODES = ("es", "en")
PARAPHRASES_PER_GOAL = 5
_LOCAL_HOSTS = ("127.0.0.1", "localhost")
_FIELD_NAME = re.compile(r"[a-z_]+")
_FIXTURE_LANGUAGE = "en"
_OUTCOME_FIELDS = {
    "menu": {"menu", "item"}, "tabs": {"tab", "fact"}, "selection": {"label", "value"},
    "slider": {"value"}, "form": {"name", "email"}, "counter": {"count"},
}
_STATUS_FIELDS = {"menu": ("item",), "selection": ("label",), "form": ("name", "email"), "counter": ("count",)}


@dataclass(frozen=True)
class Goal:
    id: str
    fixture: str
    tags: tuple[str, ...]
    max_seconds: float
    paraphrases: dict[str, tuple[str, ...]]
    variations: tuple[dict[str, str], ...]
    status_labels: dict[str, str]


@dataclass(frozen=True)
class Catalog:
    base_url: str
    goals: tuple[Goal, ...]


def parse_catalog(raw: object) -> Catalog:
    """Validate the generator data and turn it into typed goals."""
    if not isinstance(raw, dict):
        raise ValueError("generator data must be a mapping")

    base_url = _local_base_url(raw.get("base_url"))
    goals = _goals(raw.get("goals"))

    _reject_duplicate_goal_ids(goals)

    return Catalog(base_url=base_url, goals=goals)


def _local_base_url(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("generator data needs a base_url")

    parts = urlsplit(value.strip())
    if parts.scheme != "http" or parts.hostname not in _LOCAL_HOSTS:
        raise ValueError("base_url must point at 127.0.0.1 or localhost over http")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("base_url must not carry credentials, a query or a fragment")

    return value.strip().rstrip("/")


def _goals(value: object) -> tuple[Goal, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError("generator data must list at least one goal")

    return tuple(_goal(item, index) for index, item in enumerate(value))


def _goal(item: object, index: int) -> Goal:
    if not isinstance(item, dict):
        raise ValueError(f"goal #{index + 1} is not a mapping")

    goal_id = _text(item.get("id"), f"goal #{index + 1} id")
    if goal_id not in _OUTCOME_FIELDS:
        raise ValueError(f"unknown goal {goal_id!r}")

    fixture = _fixture(item.get("fixture"), goal_id)
    tags = _tags(item.get("tags"), goal_id)
    max_seconds = _positive_number(item.get("max_seconds"), goal_id)
    variations = _variations(item.get("variations"), goal_id)
    paraphrases = _paraphrases(item.get("paraphrases"), goal_id, variations)

    return Goal(id=goal_id, fixture=fixture, tags=tags, max_seconds=max_seconds,
                paraphrases=paraphrases, variations=variations,
                status_labels=_status_labels(item.get("status_labels"), goal_id))


def _status_labels(labels: object, goal_id: str) -> dict[str, str]:
    fields = _STATUS_FIELDS.get(goal_id)
    if not fields:
        return {}

    if not isinstance(labels, dict) or set(labels) != set(LANGUAGE_CODES):
        raise ValueError(f"goal {goal_id!r} needs bilingual status_labels")

    for code, translations in labels.items():
        if not isinstance(translations, dict) or set(translations) != set(fields):
            raise ValueError(f"goal {goal_id!r} needs {code} status_labels for {fields}")
        for field in fields:
            _text(translations[field], f"{goal_id} {code} status label {field}")

    return {field: labels[_FIXTURE_LANGUAGE][field].strip() for field in fields}


def _text(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where} must be a non-empty string")

    return value.strip()


def _fixture(value: object, goal_id: str) -> str:
    fixture = _text(value, f"goal {goal_id!r} fixture")
    if not fixture.endswith(".html") or "/" in fixture or "\\" in fixture or fixture.startswith("."):
        raise ValueError(f"goal {goal_id!r} needs a plain .html fixture name, got {fixture!r}")

    return fixture


def _tags(value: object, goal_id: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value or not all(isinstance(tag, str) and tag for tag in value):
        raise ValueError(f"goal {goal_id!r} needs a non-empty tags list")

    return tuple(value)


def _positive_number(value: object, goal_id: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ValueError(f"goal {goal_id!r} needs a positive max_seconds")

    return float(value)


def _variations(value: object, goal_id: str) -> tuple[dict[str, str], ...]:
    if not isinstance(value, list) or len(value) < PARAPHRASES_PER_GOAL:
        raise ValueError(f"goal {goal_id!r} needs at least {PARAPHRASES_PER_GOAL} variations")

    variations = tuple(_variation(item, goal_id, index) for index, item in enumerate(value))
    return variations


def _variation(item: object, goal_id: str, index: int) -> dict[str, str]:
    if not isinstance(item, dict) or not item:
        raise ValueError(f"goal {goal_id!r} variation #{index + 1} is not a mapping")
    if not all(isinstance(key, str) and key and isinstance(value, str) and value for key, value in item.items()):
        raise ValueError(f"goal {goal_id!r} variation #{index + 1} must map names to text")

    return dict(item)


def _paraphrases(value: object, goal_id: str, variations: tuple[dict[str, str], ...]) -> dict[str, tuple[str, ...]]:
    if not isinstance(value, dict) or set(value) != set(LANGUAGE_CODES):
        raise ValueError(f"goal {goal_id!r} needs paraphrases in {', '.join(LANGUAGE_CODES)}")

    paraphrases = {code: _templates(value[code], goal_id, code) for code in LANGUAGE_CODES}
    required = _OUTCOME_FIELDS[goal_id].copy()
    for code, templates in paraphrases.items():
        for template in templates:
            required.update(_fields(template, goal_id, code))

    for index, variation in enumerate(variations, start=1):
        missing = required - variation.keys()
        if missing:
            raise ValueError(f"goal {goal_id!r} variation #{index} needs {sorted(missing)!r}")

    return paraphrases


def _templates(value: object, goal_id: str, code: str) -> tuple[str, ...]:
    if not isinstance(value, list) or len(value) != PARAPHRASES_PER_GOAL:
        raise ValueError(f"goal {goal_id!r} needs {PARAPHRASES_PER_GOAL} paraphrases in {code}")
    if not all(isinstance(template, str) and template.strip() for template in value):
        raise ValueError(f"goal {goal_id!r} has an empty paraphrase in {code}")

    return tuple(template.strip() for template in value)


def _fields(template: str, goal_id: str, code: str) -> set[str]:
    try:
        parts = list(Formatter().parse(template))
    except ValueError as error:
        raise ValueError(f"goal {goal_id!r} has a broken {code} paraphrase: {error}") from error

    fields = set()
    for _, field, format_spec, conversion in parts:
        if field is None:
            continue
        if not _FIELD_NAME.fullmatch(field) or format_spec or conversion:
            raise ValueError(f"goal {goal_id!r} has an unsupported placeholder {field!r}")
        fields.add(field)

    return fields


def _reject_duplicate_goal_ids(goals: tuple[Goal, ...]) -> None:
    ids = [goal.id for goal in goals]
    if len(set(ids)) != len(ids):
        raise ValueError("generator data uses the same goal id twice")
