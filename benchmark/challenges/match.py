import argparse
import json
import math
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from .catalog import LANGUAGES, catalog
from .replay import script
from .schema import Challenge
from .score import evaluate


def _panel() -> dict[str, tuple[Challenge, ...]]:
    grouped = {}
    for language in LANGUAGES:
        for task in catalog(language):
            name = task.id.removesuffix("-approve").removesuffix("-decline")
            grouped.setdefault(f"{language}:{name}", []).append(task)

    return {key: tuple(tasks) for key, tasks in grouped.items()}


def _rows(value: object) -> list[dict]:
    if not isinstance(value, list) or not value or not all(isinstance(item, dict) for item in value):
        raise ValueError("expected a nonempty list of objects")

    return value


def _attempt(plans: dict, panel: dict[str, tuple[Challenge, ...]]) -> dict[str, str]:
    if not isinstance(plans, dict) or plans.keys() != panel.keys():
        raise ValueError("every run must cover the same panel")

    results = {}
    for key, replies in plans.items():
        if not isinstance(replies, list) or not all(isinstance(line, str) for line in replies):
            raise ValueError("invalid plan")

        scores = [evaluate(task, script(tuple(replies))) for task in panel[key]]
        results[key] = next((score.failure for score in scores if not score.ok), "")

    return results


def _cost(run: dict) -> float:
    cost = run.get("usd")
    if type(cost) not in (float, int) or not math.isfinite(cost) or cost < 0:
        raise ValueError("invalid run cost")

    return float(cost)


def _summarize(model: dict, panel: dict[str, tuple[Challenge, ...]]) -> dict:
    runs = _rows(model.get("runs"))
    cost = sum(map(_cost, runs))
    results = [_attempt(run.get("plans"), panel) for run in runs]
    passed = Counter(key for outcomes in results for key, error in outcomes.items() if not error)
    tasks = [{"id": key, "family": group[0].family, "passed": passed[key],
              "errors": [run[key] for run in results]} for key, group in panel.items()]
    successes = sum(passed.values())

    return {"model": model["name"], "attempts": len(runs) * len(panel), "passed": successes,
            "consistent": sum(count == len(runs) for count in passed.values()), "usd": round(cost, 6),
            "usd_per_pass": round(cost / successes, 6) if successes else None, "tasks": tasks}


def compare(document: dict) -> list[dict]:
    """Count a request once per run and require every confirmation branch to pass."""
    if not isinstance(document, dict):
        raise ValueError("expected a comparison object")

    models = _rows(document.get("models"))
    names = [model.get("name") for model in models]
    if not all(isinstance(name, str) and name.strip() for name in names) or len(names) != len(set(names)):
        raise ValueError("expected distinct model names")

    if len({len(_rows(model.get("runs"))) for model in models}) != 1:
        raise ValueError("unequal repeat counts")

    cases = document.get("panel")
    available = _panel()
    if not isinstance(cases, list) or not cases or not all(isinstance(key, str) and key in available for key in cases):
        raise ValueError("invalid panel")
    if len(set(cases)) != len(cases):
        raise ValueError("duplicate tasks")

    panel = {key: available[key] for key in cases}

    return [_summarize(model, panel) for model in models]


def main(arguments: Sequence[str] | None = None) -> int:
    """Score captured plans offline, without launching a provider."""
    parser = argparse.ArgumentParser(prog="python -m benchmark.challenges.match")
    parser.add_argument("file", type=Path)
    options = parser.parse_args(arguments)

    try:
        results = compare(json.loads(options.file.read_text(encoding="utf-8")))
    except (ValueError, OSError) as error:
        parser.error(str(error))

    print(json.dumps(results, ensure_ascii=False))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
