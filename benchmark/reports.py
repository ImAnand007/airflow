from __future__ import annotations

import json
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass

from .quality import Quality, quality_from

LANGUAGES = ("es", "en")
MIN_REPETITIONS = 2
LATENCY_METRIC = "ms_first_action"
COST_METRIC = "cost_usd"
Key = tuple[str, str]


@dataclass(frozen=True)
class TaskRow:
    id: str
    ok: bool
    latency_ms: float | None
    cost_usd: float | None
    cloud_calls: int | None
    tags: tuple[str, ...]
    setup_failed: bool
    quality: Quality | None = None


@dataclass(frozen=True)
class SavedReport:
    language: str
    rows: tuple[TaskRow, ...]


@dataclass(frozen=True)
class Configuration:
    name: str
    reports: tuple[SavedReport, ...]


def read_report(path: str, strategy: str | None = None) -> SavedReport:
    """Read and validate one saved benchmark.tasks JSON report."""
    try:
        with open(path, encoding="utf-8") as file:
            document = json.load(file)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError(f"{path}: invalid JSON") from error

    if not isinstance(document, dict) or "results" in document:
        raise ValueError(f"{path}: not a tasks report")
    if strategy is not None and document.get("routing", strategy) != strategy:
        raise ValueError(f"{path}: strategy does not match configuration")

    language = document.get("lang")
    if language not in LANGUAGES:
        raise ValueError(f"{path}: report language must be es or en")
    raw_rows = document.get("tasks")
    if not isinstance(raw_rows, list) or not raw_rows:
        raise ValueError(f"{path}: report needs a non-empty tasks list")

    rows = tuple(_parse_row(row, language, f"{path}: task #{index}")
                 for index, row in enumerate(raw_rows, start=1))
    if len({row.id for row in rows}) != len(rows):
        raise ValueError(f"{path}: duplicate task id in report")
    return SavedReport(language, rows)


def _parse_row(row: object, language: str, source: str) -> TaskRow:
    if not isinstance(row, dict):
        raise ValueError(f"{source}: task row is not a mapping")
    identifier = row.get("id")
    if not isinstance(identifier, str) or not identifier.strip():
        raise ValueError(f"{source}: task row has no id")
    if row.get("lang") not in (None, language):
        raise ValueError(f"{source}: task language does not match report language")
    ok = row.get("ok")
    if not isinstance(ok, bool):
        raise ValueError(f"{source}: ok must be a boolean")

    measurements: dict[str, float | None] = {}
    for field in (LATENCY_METRIC, COST_METRIC):
        value = row.get(field)
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                                  or not 0 <= value <= sys.float_info.max):
            raise ValueError(f"{source}: {field} must be finite, non-negative or null")
        measurements[field] = None if value is None else float(value)
    cloud_calls = row.get("cloud_calls")
    if cloud_calls is not None and (isinstance(cloud_calls, bool) or not isinstance(cloud_calls, int)
                                    or cloud_calls < 0):
        raise ValueError(f"{source}: cloud_calls must be a non-negative integer or null")
    tags = row.get("tags")
    if tags is not None and (not isinstance(tags, list)
                             or any(not isinstance(tag, str) or not tag.strip() for tag in tags)):
        raise ValueError(f"{source}: tags must be a list of non-empty strings")
    if tags and len(tags) != len(set(tags)):
        raise ValueError(f"{source}: duplicate tag")

    setup_failed = row.get("setup_failed")
    if setup_failed not in (None, 0, 1, False, True) or isinstance(setup_failed, float):
        raise ValueError(f"{source}: setup_failed must be 0 or 1")
    return TaskRow(identifier, ok, measurements[LATENCY_METRIC], measurements[COST_METRIC],
                   cloud_calls, tuple(tags or ()), bool(setup_failed), quality_from(row))


def load_configurations(groups: Sequence[Sequence[str]]) -> list[Configuration]:
    """Load each distinct group of saved reports once."""
    if len(groups) < 2:
        raise ValueError("give at least two configurations to compare")
    names = [group[0] for group in groups]
    if any(not name.strip() for name in names):
        raise ValueError("configuration names must not be empty")
    if len(set(names)) != len(names):
        raise ValueError("configuration names must be unique")

    used: set[str] = set()
    configurations = []
    for group in groups:
        name, files = group[0], list(group[1:])
        resolved = [os.path.realpath(path) for path in files]
        if not files or len(set(resolved)) != len(resolved):
            raise ValueError(f"{name}: give distinct saved report files")
        if used.intersection(resolved):
            raise ValueError(f"{name}: a report file is already used by another configuration")
        used.update(resolved)
        configurations.append(Configuration(name, tuple(read_report(path, name) for path in files)))
    return configurations


def matched_configurations(configurations: Sequence[Configuration]) -> list[dict[Key, tuple[TaskRow, ...]]]:
    """Validate repeated bilingual coverage before pairing the strategies."""
    grouped = []
    for configuration in configurations:
        reports = {language: tuple(report for report in configuration.reports if report.language == language)
                   for language in LANGUAGES}
        counts = {len(items) for items in reports.values()}
        if len(counts) != 1 or next(iter(counts)) < MIN_REPETITIONS:
            raise ValueError(f"{configuration.name}: needs at least {MIN_REPETITIONS} matched runs per language")
        grouped.append(reports)
    if len({len(reports[LANGUAGES[0]]) for reports in grouped}) != 1:
        raise ValueError("configurations must have the same number of repeated runs")

    indexes = []
    for configuration, reports in zip(configurations, grouped):
        entries = [(language, row) for language, items in reports.items() for report in items for row in report.rows]
        collected: dict[Key, list[TaskRow]] = {}
        for language, row in entries:
            collected.setdefault((language, row.id), []).append(row)
        if any(len(rows) != len(reports[LANGUAGES[0]]) for rows in collected.values()):
            raise ValueError(f"{configuration.name}: a task is missing from one of the runs")
        indexes.append({key: tuple(rows) for key, rows in collected.items()})

    for configuration, index in zip(configurations, indexes):
        _validate_configuration(configuration.name, index, indexes[0])
    return indexes


def _validate_configuration(name: str, index: dict[Key, tuple[TaskRow, ...]],
                            reference: dict[Key, tuple[TaskRow, ...]]) -> None:
    reference_tags = {row.id: row.tags for rows in reference.values() for row in rows}
    if set(index) != set(reference):
        raise ValueError(f"{name}: configurations do not cover the same tasks in Spanish and English")
    first_ids = {identifier for language, identifier in index if language == LANGUAGES[0]}
    for language in LANGUAGES[1:]:
        if {identifier for current, identifier in index if current == language} != first_ids:
            raise ValueError(f"{name}: Spanish and English runs do not cover the same tasks")
    for rows in index.values():
        tags = rows[0].tags
        if any(row.tags != tags for row in rows) or tags != reference_tags[rows[0].id]:
            raise ValueError(f"{name}: task tags differ across runs or configurations")
