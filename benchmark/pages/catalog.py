from functools import cache
from pathlib import Path

import yaml

from benchmark.pages.enums import Kind, State
from benchmark.pages.schema import Task

FOLDER = Path(__file__).parent
LANGUAGES = ("es", "en")
FIELDS = {"id", "page", "parameters", "kind", "success", "limit_in_seconds", "say"}


@cache
def catalog() -> tuple[Task, ...]:
    """Every task over the pages of this folder, in the order of the file.

    Raises:
        ValueError: If the file holds a malformed or repeated task.
    """
    rows = yaml.safe_load((FOLDER / "tasks.yaml").read_text(encoding="utf-8"))
    tasks = tuple(parse_task(row) for row in rows)

    if len({task.id for task in tasks}) != len(tasks):
        raise ValueError("two tasks share an id")

    return tasks


def page_names() -> tuple[str, ...]:
    """The pages of this folder, by the name a task uses."""
    return tuple(sorted(path.stem for path in FOLDER.glob("*.html")))


def parse_task(row: object) -> Task:
    """Read one task of the file.

    Args:
        row: The mapping as YAML gives it.

    Returns:
        The typed task.

    Raises:
        ValueError: If a field is missing, unknown or out of its range.
    """
    if not isinstance(row, dict) or row.keys() != FIELDS:
        raise ValueError(f"a task needs exactly these fields: {', '.join(sorted(FIELDS))}")

    if row["page"] not in page_names():
        raise ValueError(f"{row['id']}: there is no page {row['page']!r}")

    if tuple(row["say"]) != LANGUAGES or not all(row["say"].values()):
        raise ValueError(f"{row['id']}: a request is missing in {' or '.join(LANGUAGES)}")

    if row["limit_in_seconds"] <= 0:
        raise ValueError(f"{row['id']}: the time limit must be positive")

    return Task(id=row["id"], page=row["page"], requests=row["say"], kind=Kind(row["kind"]),
                parameters={name: str(setting) for name, setting in row["parameters"].items()},
                success=frozenset(State(state) for state in row["success"]),
                limit_in_seconds=row["limit_in_seconds"])
