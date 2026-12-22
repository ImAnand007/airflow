import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path

from benchmark.comparison import IdSummary, Sample, summarize_runs
from benchmark.comparison_report import fmt_number
from benchmark.pages.enums import State
from benchmark.pages.schema import Attempt, Reading, Task

TITLE_PATTERN = re.compile(r"(?P<name>[^|]+?) \| state=(?P<state>[a-z]+) moves=(?P<moves>\d+) "
                           r"seconds=(?P<seconds>\d+(?:\.\d+)?)")
MISSING = "-"


def parse_title(title: str) -> Reading:
    """Read what a page wrote in its window's title, with whatever the browser added around it.

    Args:
        title: The title of the window or the tab.

    Returns:
        The name of the page, its state, the moves and the seconds.

    Raises:
        ValueError: If the title is not one of these pages'.
    """
    match = TITLE_PATTERN.search(title)
    if match is None:
        raise ValueError(f"not the title of a benchmark page: {title!r}")

    return Reading(match["name"].strip(), State(match["state"]), int(match["moves"]), float(match["seconds"]))


def is_success(task: Task, attempt: Attempt) -> bool:
    """Whether an attempt ended in a state the task accepts and inside its time limit."""
    return attempt.state in task.success and attempt.seconds <= task.limit_in_seconds


def write_attempt(path: Path, attempt: Attempt) -> None:
    """Add one attempt as a line at the end of a results file."""
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(asdict(attempt), ensure_ascii=False) + "\n")


def read_attempts(path: Path) -> list[Attempt]:
    """Read a results file with one JSON object per line.

    Args:
        path: The file, with agent, task, language, state, moves and seconds on each line.

    Returns:
        The attempts in the order of the file.

    Raises:
        ValueError: If a line lacks a field or holds an unknown state.
    """
    lines = path.read_text(encoding="utf-8").splitlines()
    return [_parse_attempt(json.loads(line), f"{path}:{number}")
            for number, line in enumerate(lines, 1) if line.strip()]


def render_table(attempts: Sequence[Attempt], tasks: Sequence[Task]) -> str:
    """Compare the agents task by task, as a markdown table.

    A cell reads "passed/tried, seconds, moves", where the last two are the medians of the attempts that
    passed. The totals only add the time of the tasks that every agent passed, so they stay comparable.

    Args:
        attempts: What each agent did, in any order.
        tasks: The catalog the attempts refer to.

    Returns:
        The table.

    Raises:
        ValueError: If an attempt names a task that is not in the catalog.
    """
    known = {task.id: task for task in tasks}
    unknown = sorted({attempt.task for attempt in attempts} - known.keys())
    if unknown:
        raise ValueError(f"unknown tasks: {', '.join(unknown)}")

    agents = sorted({attempt.agent for attempt in attempts})
    summaries = {agent: _summarize([one for one in attempts if one.agent == agent], known) for agent in agents}
    tried = [task.id for task in tasks if any(task.id in summary for summary in summaries.values())]

    lines = ["| task | " + " | ".join(agents) + " |", "|---|" + "---|" * len(agents)]
    lines.extend(f"| {task} | " + " | ".join(_cell(summaries[agent].get(task)) for agent in agents) + " |"
                 for task in tried)

    return "\n".join([*lines, *_totals(summaries, tried)])


def _parse_attempt(row: object, source: str) -> Attempt:
    if not isinstance(row, dict) or row.keys() != Attempt.__dataclass_fields__.keys():
        raise ValueError(f"{source}: a result needs {', '.join(Attempt.__dataclass_fields__)}")

    return Attempt(agent=row["agent"], task=row["task"], language=row["language"], state=State(row["state"]),
                   moves=int(row["moves"]), seconds=float(row["seconds"]))


def _summarize(attempts: Sequence[Attempt], tasks: Mapping[str, Task]) -> dict[str, IdSummary]:
    runs: list[dict[str, Sample]] = []
    for attempt in attempts:
        run = next((run for run in runs if attempt.task not in run), None)
        if run is None:
            run = {}
            runs.append(run)
        run[attempt.task] = _sample(attempt, tasks[attempt.task])

    return {summary.id: summary for summary in summarize_runs([list(run.values()) for run in runs])}


def _sample(attempt: Attempt, task: Task) -> Sample:
    if not is_success(task, attempt):
        return Sample(attempt.task, False, {}, {})

    return Sample(attempt.task, True, {"seconds": attempt.seconds, "moves": attempt.moves}, {})


def _median(summary: IdSummary, metric: str) -> float | None:
    median = summary.outcome[metric].median if metric in summary.outcome else None
    return None if median is None else round(median, 1)


def _passed(summary: IdSummary) -> tuple[int, int]:
    return sum(is_ok is True for is_ok in summary.ok_runs), sum(is_ok is not None for is_ok in summary.ok_runs)


def _cell(summary: IdSummary | None) -> str:
    if summary is None:
        return MISSING

    passed, tried = _passed(summary)
    if not passed:
        return f"{passed}/{tried}"

    seconds, moves = fmt_number(_median(summary, "seconds")), fmt_number(_median(summary, "moves"))
    return f"{passed}/{tried}, {seconds} s, {moves} moves"


def _totals(summaries: Mapping[str, dict[str, IdSummary]], tried: Sequence[str]) -> list[str]:
    counts = [[_passed(summary) for summary in by_task.values()] for by_task in summaries.values()]
    passed = [f"{sum(ok for ok, _ in count)}/{sum(runs for _, runs in count)}" for count in counts]
    shared = [task for task in tried
              if all(task in by_task and _passed(by_task[task])[0] for by_task in summaries.values())]
    seconds = [round(sum(_median(by_task[task], "seconds") or 0 for task in shared), 1)
               for by_task in summaries.values()]

    return ["| **passed** | " + " | ".join(passed) + " |",
            f"| **seconds, tasks that all passed ({len(shared)})** | " + " | ".join(map(fmt_number, seconds)) + " |"]
