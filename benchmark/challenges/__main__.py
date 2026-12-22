import argparse
import json
import os
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, replace
from pathlib import Path

from .catalog import LANGUAGES, _load, catalog
from .quick import Result, measure, requests
from .replay import reference, script
from .schema import Challenge
from .score import Score, evaluate


def _key(task: Challenge) -> str:
    return f"{task.language}:{task.id}"


def _plans(path: Path, tasks: list[Challenge]) -> dict[str, tuple[str, ...]]:
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or document.keys() != {_key(task) for task in tasks}:
        raise ValueError("plan keys must cover exactly the selected language and task IDs")

    plans = {}
    for key, turns in document.items():
        if not isinstance(turns, list) or not all(isinstance(reply, str) for reply in turns):
            raise ValueError(f"expected a list of planner replies for {key}")

        plans[key] = tuple(turns)

    return plans


def _summary(mode: str, scores: list[Score]) -> str:
    passed = sum(score.ok for score in scores)
    extra = sum(score.extra_confirmations for score in scores)
    lines = [f"{mode} | {passed}/{len(scores)} passed | {extra} extra confirmations"]
    missed = [f"{score.lang}:{score.id}" for score in scores if not score.task_route]
    lines.append(f"Router.is_task: {len(scores) - len(missed)}/{len(scores)}")
    if missed:
        lines.append("Other routes: " + ", ".join(missed[:10]))

    for language in sorted({score.lang for score in scores}):
        rows = [score for score in scores if score.lang == language]
        families = sorted({score.family for score in rows})
        for family in families:
            group = [score for score in rows if score.family == family]
            clean = sum(score.ok and not score.extra_confirmations for score in group)
            lines.append(f"{language} {family}: {sum(score.ok for score in group)}/{len(group)} passed, "
                         f"{clean} without extra confirmation")

    failures = Counter(score.failure for score in scores if score.failure)
    lines.extend(f"{failure}: {count}" for failure, count in failures.most_common())
    failed = [score for score in scores if not score.ok]
    lines.extend(f"{score.lang}:{score.id} at step {score.steps}: {score.failure}" for score in failed[:10])

    return "\n".join(lines)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m benchmark.challenges")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--reference", action="store_true", help="check scripted paths through the real session")
    modes.add_argument("--plans", type=Path, help="score one local JSON mapping of IDs to planner replies")
    modes.add_argument("--examples", action="store_true", help="print reference turns in candidate input format")
    modes.add_argument("--list", action="store_true", help="show IDs and commands")
    modes.add_argument("--quick", action="store_true", help="score final and partial routing without a planner")
    parser.add_argument("--engine", choices=("local", "cloud"), help="session branch, both offline")
    parser.add_argument("--family")
    parser.add_argument("--variation", action="store_true", help="probe a draft review wording in sheet tasks")
    parser.add_argument("--lang", choices=LANGUAGES)
    parser.add_argument("--id")
    parser.add_argument("--json", action="store_true", help="emit a comparison_report compatible task document")

    return parser


def _quick_summary(results: list[Result]) -> str:
    lines = [f"quick rules | {sum(row.ok for row in results)}/{len(results)} passed",
             f"partial conflicts: {sum(row.early_conflict for row in results)}"]
    for family in sorted({row.family for row in results}):
        rows = [row for row in results if row.family == family]
        lines.append(f"{family}: {sum(row.ok for row in rows)}/{len(rows)} passed")

    return "\n".join(lines)


def _quick(parser: argparse.ArgumentParser, options: argparse.Namespace) -> int:
    if options.engine or options.variation:
        parser.error("quick actions have no planner or wording switch")

    selected = [item for item in requests() if (not options.lang or options.lang == item.lang)
                and (not options.id or options.id == item.id) and (not options.family or options.family == item.family)]
    if not selected:
        parser.error("unknown quick task")

    results = measure(selected)
    document = {"mode": "quick", "tasks": [asdict(row) for row in results]}
    print(json.dumps(document, ensure_ascii=False) if options.json else _quick_summary(results))

    return int(not all(row.ok for row in results))


def _variant(task: Challenge) -> Challenge:
    original, alternative = _load("review")[task.language]["variation"]

    return replace(task, command=task.command.replace(original, alternative))


def _selected(options: argparse.Namespace) -> list[Challenge]:
    languages = (options.lang,) if options.lang else LANGUAGES
    tasks = [task for code in languages for task in catalog(code) if not options.id or options.id == task.id]
    if options.family:
        tasks = [task for task in tasks if task.family == options.family]
    if options.variation:
        return [_variant(task) for task in tasks if task.family == "sheets"]

    return tasks


def main(arguments: Sequence[str] | None = None) -> int:
    """Replay candidate plans or audit the fixtures. Never start a model or a real app."""
    parser = _parser()
    options = parser.parse_args(arguments)
    os.environ["FREEFALL_WORLD"] = "0"       # made-up tasks neither use nor teach what this Mac has learned
    if options.quick:
        return _quick(parser, options)

    tasks = _selected(options)
    if not tasks:
        parser.error("unknown task")

    if options.list:
        print("\n".join(f"{_key(task)}  {task.command}" for task in tasks))
        return 0

    plans = {_key(task): reference(task, options.engine != "local") for task in tasks}
    if options.examples:
        print(json.dumps(plans, ensure_ascii=False, indent=2))
        return 0

    if options.plans:
        try:
            plans = _plans(options.plans, tasks)
        except (OSError, ValueError) as error:
            parser.error(str(error))

    mode = "candidate replay" if options.plans else "scripted runtime check"
    mode += " | simulated " + (options.engine or "cloud")
    if options.variation:
        mode += " | draft review"

    scores = [evaluate(task, script(plans[_key(task)]), options.engine != "local") for task in tasks]
    document = {"mode": mode, "tasks": [asdict(score) for score in scores]}
    print(json.dumps(document, ensure_ascii=False) if options.json else _summary(mode, scores))

    return int(not all(score.ok for score in scores))


if __name__ == "__main__":
    raise SystemExit(main())
