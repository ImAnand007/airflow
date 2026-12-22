from __future__ import annotations

import argparse
import os
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

from benchmark.learning.report import summary, table, worsened
from benchmark.learning.scenarios import TASKS
from benchmark.learning.schema import Asked, Comparison, Condition, Route, Step, Task
from benchmark.learning.session import measure

DEFAULT_TURN_MS = 1000.0
CONDITIONS = (
    Condition("first time"),
    Condition("repeated"),
    Condition("other words", has_other_words=True),
    Condition("other value", has_other_value=True),
    Condition("changed", is_changed=True, may_miss=True),
    Condition("changed, again", is_changed=True),
)


def compare(turn_seconds: float) -> list[Comparison]:
    """Run every task in every condition without learning and with it, all of them learned in one new file."""
    with tempfile.TemporaryDirectory() as folder, _environment(_own_files(Path(folder))):
        return [_compared(task, condition, turn_seconds) for condition in CONDITIONS for task in TASKS]


def conclude(comparisons: Sequence[Comparison]) -> int:
    """Print the comparison, and give the exit code: a task that got worse with learning is a failure."""
    print(f"{table(comparisons)}\n\n{summary(comparisons)}")

    return int(any(map(worsened, comparisons)))


def main(argv: list[str] | None = None) -> int:
    """Run the benchmark from the command line."""
    parser = argparse.ArgumentParser(prog="benchmark.learning", description="Offline benchmark of learning.")
    parser.add_argument("--turn-ms", type=float, default=DEFAULT_TURN_MS, help="simulated time of a planner turn")
    turn_ms = parser.parse_args(argv).turn_ms

    print(f"All times are simulated: every planner turn takes {turn_ms:g} ms, and no model or app was timed.\n")

    return conclude(compare(turn_ms / 1000.0))


def _compared(task: Task, condition: Condition, turn_seconds: float) -> Comparison:
    asked = _asked(task, condition)
    with _environment({"FREEFALL_WORLD": "0"}):
        without = measure(asked, turn_seconds)
    with _environment({"FREEFALL_WORLD": "1"}):
        learned = measure(asked, turn_seconds)

    return Comparison(task.name, condition, without, learned)


def _asked(task: Task, condition: Condition) -> Asked:
    value = task.values[condition.has_other_value]
    route = task.changed if condition.is_changed else task.route
    request = task.other_words if condition.has_other_words else task.request
    steps = tuple(Step(step.verb, step.control.format(value=value), step.text.format(value=value))
                  for step in route.steps)

    return Asked(request.format(value=value), task.lang, value, Route(route.apps, steps),
                 tuple(one.format(value=value) for one in task.leaves),
                 {app: name.format(value=value) for app, name in task.skills.items()}, task.others)


def _own_files(folder: Path) -> dict[str, str]:
    """Files of this run, so it neither reads nor changes what the person's Mac keeps."""
    names = {"FREEFALL_WORLD_FILE": "world.yaml", "FREEFALL_WORLD_BASE": "base", "FREEFALL_RECALL": "recall.json",
             "FREEFALL_APP_NOTES": "notes.json"}

    return {variable: str(folder / name) for variable, name in names.items()}


@contextmanager
def _environment(variables: Mapping[str, str]) -> Iterator[None]:
    before = {name: os.environ.get(name) for name in variables}
    os.environ.update(variables)
    try:
        yield
    finally:
        for name, value in before.items():
            os.environ.pop(name) if value is None else os.environ.update({name: value})
