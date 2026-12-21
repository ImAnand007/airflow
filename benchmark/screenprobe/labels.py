from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

LABELS_FILE = Path(__file__).with_name("labels.yaml")
DIALOG_NAMES = ("save", "delete", "export")


@dataclass(frozen=True)
class DialogLabels:
    title: str
    message: str
    primary: str
    secondary: str


@dataclass(frozen=True)
class MailLabels:
    app: str
    heading: str
    search: str
    compose: str
    open_text: str
    folders: tuple[str, ...]
    rows: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class FilesLabels:
    app: str
    heading: str
    share: str
    save: str
    tabs: tuple[str, ...]
    files: tuple[str, ...]
    archive: str
    lines: tuple[str, ...]


@dataclass(frozen=True)
class TasksLabels:
    app: str
    heading: str
    add: str
    filter_text: str
    complete: str
    details: str
    groups: tuple[str, ...]
    tasks: tuple[str, ...]


@dataclass(frozen=True)
class LanguageLabels:
    mail: MailLabels
    files: FilesLabels
    tasks: TasksLabels
    dialogs: dict[str, DialogLabels]


def load_languages(path: Path = LABELS_FILE) -> tuple[LanguageLabels, LanguageLabels]:
    """Read and validate the English and Spanish label sets."""
    with path.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)

    return parse_document(raw)


def parse_document(raw: object) -> tuple[LanguageLabels, LanguageLabels]:
    """Validate an already parsed label document into typed labels."""
    document = _mapping(raw)

    return parse_language(document["en"]), parse_language(document["es"])


def parse_language(raw: object) -> LanguageLabels:
    """Validate one language section of the label document."""
    section = _mapping(raw)
    dialogs = {
        name: _parse_dialog(_mapping(section[f"dialog_{name}"]))
        for name in DIALOG_NAMES
    }

    return LanguageLabels(
        mail=_parse_mail(_mapping(section["mail"])),
        files=_parse_files(_mapping(section["files"])),
        tasks=_parse_tasks(_mapping(section["tasks"])),
        dialogs=dialogs,
    )


def _parse_mail(raw: dict[str, object]) -> MailLabels:
    return MailLabels(
        app=_text(raw["app"]),
        heading=_text(raw["heading"]),
        search=_text(raw["search"]),
        compose=_text(raw["compose"]),
        open_text=_text(raw["open_text"]),
        folders=_strings(raw["folders"]),
        rows=_pairs(raw["rows"]),
    )


def _parse_files(raw: dict[str, object]) -> FilesLabels:
    return FilesLabels(
        app=_text(raw["app"]),
        heading=_text(raw["heading"]),
        share=_text(raw["share"]),
        save=_text(raw["save"]),
        tabs=_strings(raw["tabs"]),
        files=_strings(raw["files"]),
        archive=_text(raw["archive"]),
        lines=_strings(raw["lines"]),
    )


def _parse_tasks(raw: dict[str, object]) -> TasksLabels:
    return TasksLabels(
        app=_text(raw["app"]),
        heading=_text(raw["heading"]),
        add=_text(raw["add"]),
        filter_text=_text(raw["filter"]),
        complete=_text(raw["complete"]),
        details=_text(raw["details"]),
        groups=_strings(raw["groups"]),
        tasks=_strings(raw["tasks"]),
    )


def _parse_dialog(raw: dict[str, object]) -> DialogLabels:
    return DialogLabels(
        title=_text(raw["title"]),
        message=_text(raw["message"]),
        primary=_text(raw["primary"]),
        secondary=_text(raw["secondary"]),
    )


def _mapping(raw: object) -> dict[str, object]:
    if not isinstance(raw, dict):
        raise ValueError("labels section must be a mapping")
    return raw


def _text(raw: object) -> str:
    if not isinstance(raw, str) or not raw:
        raise ValueError("label must be a non-empty string")
    return raw


def _strings(raw: object) -> tuple[str, ...]:
    if not isinstance(raw, list):
        raise ValueError("labels must be a list")
    return tuple(_text(entry) for entry in raw)


def _pairs(raw: object) -> tuple[tuple[str, str], ...]:
    if not isinstance(raw, list):
        raise ValueError("rows must be a list")
    rows = []
    for entry in raw:
        if not isinstance(entry, list) or len(entry) != 2:
            raise ValueError("row must have two labels")
        rows.append((_text(entry[0]), _text(entry[1])))
    return tuple(rows)
