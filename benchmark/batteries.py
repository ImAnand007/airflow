from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from benchmark import archives, comparison, comparison_report
from runtime import lang as L

OUT = os.path.join(L.ROOT, "benchmark", "out")
ARCHIVE_ROOT = os.path.join(OUT, "batteries")
EVAL = os.path.join(L.ROOT, "data", "eval")
LANGS = ("es", "en")
PASSES = 3
SET = "day1"
PYTHON = sys.executable
DESCRIPTION = "Run the owner's validation batteries three times and compare the runs."
EVAL_FILES = (f"{SET}.es.jsonl", f"{SET}.en.jsonl", "voices.yaml", "web_tasks.yaml",
              "interface_tasks.yaml", "background_tasks.yaml")


class Runner(Protocol):
    def __call__(self, argv: Sequence[str]) -> int:
        """Run one command with its fixed argv and return the exit code."""


def subprocess_runner(argv: Sequence[str]) -> int:
    """The real runner: one command, fixed argv, no shell, from the repository root."""
    return subprocess.run(list(argv), cwd=L.ROOT).returncode


@dataclass(frozen=True)
class Output:
    name: str
    archived: str
    is_timestamped: bool = False


@dataclass(frozen=True)
class Battery:
    name: str
    argv: tuple[str, ...]
    outputs: tuple[Output, ...]


@dataclass(frozen=True)
class Layout:
    out: str = OUT
    evaluation: str = EVAL
    archive: str = ARCHIVE_ROOT


@dataclass(frozen=True)
class Pass:
    runner: Runner
    layout: Layout
    run_folder: str


def battery_definitions() -> tuple[Battery, ...]:
    """The four batteries, each with fixed argv and the outputs it writes."""
    return (Battery("commands", (PYTHON, "-m", "benchmark.run", "--set", SET, "--lang", "es", "--lang", "en"),
                    (Output(f"{SET}-", "commands.json", is_timestamped=True),)),
            _task_battery("web", "web_tasks.yaml"),
            _task_battery("interface", "interface_tasks.yaml"),
            _task_battery("background", "background_tasks.yaml"))


def _task_battery(name: str, file_name: str) -> Battery:
    prefix = "background" if name == "background" else "tasks"
    argv = (PYTHON, "-m", "benchmark.tasks", "--skip-preapproved", "--file", os.path.join(EVAL, file_name), "--lang", "es", "--lang", "en")
    outputs = tuple(Output(f"{prefix}.{code}.json", f"{name}.{code}.json") for code in LANGS)
    return Battery(name, argv, outputs)


def require_setup(layout: Layout) -> None:
    """Refuse to run when the interpreter or an evaluation file is missing, or the output folder cannot be made.

    Raises:
        ValueError: If the interpreter, a file the batteries read or the folder they write to is unavailable.
    """
    missing = [name for name in EVAL_FILES if not os.path.isfile(os.path.join(layout.evaluation, name))]
    if missing:
        raise ValueError("the evaluation files are missing: " + ", ".join(missing))

    if not os.path.isfile(PYTHON):
        raise ValueError(f"the interpreter {PYTHON} is missing")

    try:
        os.makedirs(layout.out, exist_ok=True)
    except OSError as error:
        raise ValueError(f"the output folder {layout.out} cannot be made: {error}") from error


def capture(battery: Battery, run_pass: Pass) -> None:
    """Run one battery and move each fresh output into the pass's folder.

    Raises:
        ValueError: If the battery failed or did not write a fresh output.
    """
    before = archives.snapshot(run_pass.layout.out)

    code = run_pass.runner(battery.argv)
    if code != 0:
        raise ValueError(f"the {battery.name} battery failed with exit code {code}")

    for output in battery.outputs:
        if output.is_timestamped:
            fresh = archives.require_fresh_timestamped(run_pass.layout.out, before, output.name)
        else:
            fresh = archives.require_fresh_named(run_pass.layout.out, before, (output.name,))
        archives.archive(fresh, (output.archived,), run_pass.run_folder)


def execute(runner: Runner, folder: str, layout: Layout = Layout()) -> list[tuple[str, str]]:
    """Run three passes of every battery, keep each output apart, then compare the runs.

    Args:
        runner: Runs one command with its fixed argv.
        folder: The folder created for this validation; an existing one is refused.
        layout: Where the outputs, the evaluation files and the archive live.

    Returns:
        (label, report) per battery and language.

    Raises:
        ValueError: If setup fails, a battery fails, or an output is missing or stale.
    """
    require_setup(layout)
    os.makedirs(folder, exist_ok=False)

    passes = [Pass(runner, layout, os.path.join(folder, f"run{index + 1}")) for index in range(PASSES)]
    for run_pass in passes:
        os.makedirs(run_pass.run_folder)
        for battery in battery_definitions():
            capture(battery, run_pass)

    return compare([run_pass.run_folder for run_pass in passes], os.path.join(folder, "comparison"))


def compare(run_folders: Sequence[str], folder: str) -> list[tuple[str, str]]:
    """Compare the same task and language across the runs, one report per battery and language.

    Args:
        run_folders: One folder per run, in run order.
        folder: Where the comparison reports are written.

    Returns:
        (label, report) per comparison, in the checklist's order.
    """
    os.makedirs(folder, exist_ok=True)
    labels = [f"run {index + 1}" for index in range(len(run_folders))]
    plans = [("commands", "commands.json")]
    for name in ("web", "interface", "background"):
        plans.extend((f"{name}.{code}", f"{name}.{code}.json") for code in LANGS)

    reports = []
    for label, file_name in plans:
        runs = [comparison_report.read_samples(os.path.join(run_folder, file_name)) for run_folder in run_folders]
        text = comparison_report.render(comparison.summarize_runs(runs), labels)
        with open(os.path.join(folder, f"{label}.md"), "w", encoding="utf-8") as file:
            file.write(text + "\n")
        reports.append((label, text))

    return reports


def proposed_folder(root: str = ARCHIVE_ROOT) -> str:
    """The folder this validation would create: named by the moment it starts."""
    return os.path.join(root, time.strftime("%Y%m%d-%H%M%S"))


def plan_text(folder: str, layout: Layout = Layout()) -> str:
    """What an execution would do, printed instead of running anything."""
    lines = ["# validation batteries", "",
             "This is the plan: nothing is run. Pass --execute to run it on the Mac.",
             f"the commands write into {layout.out}",
             f"this validation would be kept in {folder}", "",
             "preconditions (documentation/VALIDATION.md):",
             "- quit Freefall.app: its overlay and commands would be counted as disturbances",
             "- the terminal has Accessibility and Automation permission",
             "- the Mac is off battery, off full screen, on the expected browser",
             "- hands off the keyboard, mouse and trackpad during a background run",
             "- tasks with simulated consent are skipped, including the three web login cases",
             "- no cloud opt-in is added; the run uses the owner's own configuration", ""]

    for battery in battery_definitions():
        lines.append(f"[{battery.name}] " + " ".join(battery.argv))
        lines.extend(f"  -> {output.archived}" for output in battery.outputs)
        lines.append("")

    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmark.batteries", description=DESCRIPTION)
    parser.add_argument("--execute", action="store_true",
                        help="run the three passes on the real Mac (the owner only); "
                             "without it, print the plan and run nothing")
    arguments = parser.parse_args(argv)

    if not arguments.execute:
        print(plan_text(proposed_folder()))
        return 0

    try:
        reports = execute(subprocess_runner, proposed_folder())
    except (OSError, ValueError) as error:
        print(f"the validation did not run: {error}", file=sys.stderr)
        return 1

    for _label, text in reports:
        print(text)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
