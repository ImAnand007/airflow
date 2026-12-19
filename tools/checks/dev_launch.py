from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD_SCRIPT = Path("clients/macos/scripts/build-app.sh")
BUILD_ARGUMENTS = ("--defer-signing", "--development")
APP_BUNDLE = Path("clients/macos/build/development/Freefall.app")
APP_BINARY = APP_BUNDLE / "Contents/MacOS/Freefall"
CODESIGN = "/usr/bin/codesign"
CHECKOUT_PYTHON = Path(".venv/bin/python")
SETUP_VARIABLES = ("FREEFALL_SETUP_URL", "CHE_SETUP_URL")
OFFLINE_VARIABLES = {
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "FREEFALL_CLOUD": "0",
    "FREEFALL_MODELS_OFFLINE": "1",
}
SERVER_FILES = (Path("runtime/server.py"), Path("runtime/server/__main__.py"))
Runner = Callable[..., subprocess.CompletedProcess]


@dataclass(frozen=True)
class DevPlan:
    build_command: tuple[str, ...]
    sign_command: tuple[str, ...]
    launch_command: tuple[str, ...]
    environment: dict[str, str]
    missing_prerequisites: tuple[str, ...]
    is_offline: bool = False


@dataclass(frozen=True)
class LaunchContext:
    root: Path
    environment: Mapping[str, str]
    run: Runner


def default_context() -> LaunchContext:
    """Return the process context used by the command line entry point."""
    return LaunchContext(ROOT, os.environ, subprocess.run)


def is_executable(path: Path) -> bool:
    """Report whether a path is an executable file."""
    return path.is_file() and os.access(path, os.X_OK)


def has_readable_server(directory: Path) -> bool:
    """Report whether a directory holds a readable runtime server module."""
    return any(candidate.is_file() and os.access(candidate, os.R_OK)
               for candidate in (directory / path for path in SERVER_FILES))


def missing_prerequisites(root: Path) -> tuple[str, ...]:
    """Return what prevents launching the checkout core from the given root."""
    missing: list[str] = []
    if not is_executable(root / CHECKOUT_PYTHON):
        missing.append("checkout Python interpreter not found: run make setup")
    if not has_readable_server(root):
        missing.append("runtime server module not found under runtime/")
    if not (root / BUILD_SCRIPT).is_file():
        missing.append(f"macOS build script not found at {root / BUILD_SCRIPT}")
    return tuple(missing)


def checkout_environment(root: Path, inherited: Mapping[str, str], is_offline: bool = False) -> dict[str, str]:
    """Build the launch environment with the checkout overrides and no setup address."""
    environment = dict(inherited)
    environment["FREEFALL_CORE_DIR"] = str(root)
    environment["FREEFALL_CORE_PYTHON"] = str(root / CHECKOUT_PYTHON)
    for variable in SETUP_VARIABLES:
        environment.pop(variable, None)
    if is_offline:
        environment.update(OFFLINE_VARIABLES)
    return environment


def build_plan(root: Path, environment: Mapping[str, str], is_offline: bool = False) -> DevPlan:
    """Build the build, sign and launch plan without changing anything on disk."""
    resolved = root.resolve()
    return DevPlan(
        build_command=("sh", str(resolved / BUILD_SCRIPT), *BUILD_ARGUMENTS),
        sign_command=(CODESIGN, "--force", "--sign", "-", str(resolved / APP_BUNDLE)),
        launch_command=(str(resolved / APP_BINARY),),
        environment=checkout_environment(resolved, environment, is_offline),
        missing_prerequisites=missing_prerequisites(resolved),
        is_offline=is_offline,
    )


def format_plan(plan: DevPlan) -> str:
    """Render a dev plan and its blockers as text."""
    lines = [
        "build: " + shlex.join(plan.build_command),
        "sign: " + shlex.join(plan.sign_command),
        "launch: " + shlex.join(plan.launch_command),
        "environment:",
        "  FREEFALL_CORE_DIR=" + shlex.quote(plan.environment["FREEFALL_CORE_DIR"]),
        "  FREEFALL_CORE_PYTHON=" + shlex.quote(plan.environment["FREEFALL_CORE_PYTHON"]),
        "  setup downloads disabled: " + ", ".join(SETUP_VARIABLES) + " removed",
    ]
    if plan.is_offline:
        lines.append("offline environment:")
        for name, value in OFFLINE_VARIABLES.items():
            lines.append(f"  {name}={value}")
        lines.append(
            "offline scope: disables model hub downloads, project pack downloads and cloud planner for the child"
        )
        lines.append("offline limits: not process network isolation or OS navigation")
        lines.append("offline packs: runtime/models.py fails closed when required project packs are missing")
    if plan.missing_prerequisites:
        for problem in plan.missing_prerequisites:
            lines.append("missing: " + problem)
    else:
        lines.append("ready: development app uses only the checkout core")
    return "\n".join(lines)


def run_plan(plan: DevPlan, run: Runner = subprocess.run) -> int:
    """Execute a dev plan unless a prerequisite blocks it."""
    if plan.missing_prerequisites:
        for problem in plan.missing_prerequisites:
            print("missing: " + problem, file=sys.stderr)
        return 1
    for command in (plan.build_command, plan.sign_command):
        completed = run(list(command), check=False)
        if completed.returncode != 0:
            return completed.returncode
    binary = Path(plan.launch_command[0])
    if not is_executable(binary):
        print(f"app binary not found after build: {binary}", file=sys.stderr)
        return 1
    return run(plan.launch_command, env=plan.environment, check=False).returncode


def parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    """Parse the command line flags."""
    parser = argparse.ArgumentParser(
        prog="python tools/checks/dev_launch.py",
        description="Build and launch the native Swift development app against the checkout core.",
    )
    parser.add_argument("--dry-run", action="store_true", help="print the plan without building or launching")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="disable model hub and project pack downloads and the cloud planner in the launched child environment",
    )
    return parser.parse_args(argv)


def execute(argv: Sequence[str] | None, context: LaunchContext) -> int:
    """Run one command line invocation against a launch context."""
    arguments = parse_arguments(argv)
    plan = build_plan(context.root, context.environment, arguments.offline)
    if arguments.dry_run:
        print(format_plan(plan))
        return 0
    return run_plan(plan, context.run)


def main(argv: Sequence[str] | None = None, context: LaunchContext | None = None) -> int:
    """Run the dev launcher command line entry point."""
    return execute(argv, context or default_context())


if __name__ == "__main__":
    raise SystemExit(main())
