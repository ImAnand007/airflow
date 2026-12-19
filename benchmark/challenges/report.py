import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from .catalog import LANGUAGES, catalog
from .quick import requests


def _key(item: dict) -> str:
    return f"{item['lang']}:{item['id']}"


def _read(directory: Path, name: str, expected: set[str]) -> dict:
    document = json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
    tasks = document["tasks"]
    rows = {_key(row): row for row in tasks}
    if len(rows) != len(tasks) or rows.keys() != expected:
        raise ValueError(f"{name} has missing, duplicate or unexpected tasks")

    return rows


def _quick(directory: Path) -> list[list]:
    commands = {f"{task.lang}:{task.id}": task.command for task in requests()}
    results = _read(directory, "quick", set(commands))
    rows = []
    for key, item in results.items():
        verdict = item["failure"] or "pass"
        if item["early_conflict"]:
            verdict += " / partial conflict"

        expected = item["expected"] + (" + play" if item["expected_follow"] else "")
        actual = item["actual"] + (" + play" if item["follow"] else "")
        rows.append([key, item["family"], commands[key], verdict, expected, actual])

    return rows


def _plans(directory: Path) -> list[list]:
    commands = {f"{code}:{task.id}": task.command for code in LANGUAGES for task in catalog(code)}
    cloud = _read(directory, "cloud", set(commands))
    local = _read(directory, "local", set(commands))
    variant = _read(directory, "variation", {key for key in commands if ":sheet-" in key})
    rows = []
    for key, item in cloud.items():
        review = variant[key]["failure"] or "pass" if key in variant else "-"
        rows.append([key, item["family"], commands[key], item["failure"] or "pass", local[key]["failure"] or "pass",
                     item["steps"], "task" if item["task_route"] else "other", item["extra_confirmations"], review])

    return rows


def _models(directory: Path) -> tuple[list, list]:
    path = directory / "scores.json"
    if not path.exists():
        return [], []

    models = json.loads(path.read_text(encoding="utf-8"))
    overview, rows = [], []
    commands = {}
    for code in LANGUAGES:
        for task in catalog(code):
            name = task.id.removesuffix("-approve").removesuffix("-decline")
            commands[f"{code}:{name}"] = task.command

    for model in sorted(models, key=lambda item: (-item["passed"], item["usd"])):
        overview.append([model["model"], model["passed"], model["attempts"], model["consistent"],
                         model["usd"], model["usd_per_pass"]])
        for task in model["tasks"]:
            verdicts = ", ".join(error or "pass" for error in task["errors"])
            rows.append([task["id"], task["family"], commands[task["id"]], model["model"], verdicts])

    return overview, rows


def render(directory: Path) -> str:
    """Create a standalone offline report without embedding executable model output."""
    overview, trials = _models(directory)
    data = {"models": overview, "trials": trials, "quick": _quick(directory), "plans": _plans(directory)}
    content = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")

    return template.replace("<!--results-->", content)


def main(arguments: Sequence[str] | None = None) -> int:
    """Print the report for an existing complete set of offline results."""
    parser = argparse.ArgumentParser(prog="python -m benchmark.challenges.report")
    parser.add_argument("directory", type=Path)
    options = parser.parse_args(arguments)

    try:
        print(render(options.directory))
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
