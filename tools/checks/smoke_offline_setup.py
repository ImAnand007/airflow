from __future__ import annotations

import platform
import shlex
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from tools.checks import verify_offline_dmg
from tools.checks.offline_fixture import build_fixture

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE_PREFIX = "freefall-smoke-offline-setup-"
DIRECTORY_MODE = 0o700
COMMAND_TIMEOUT_IN_SECONDS = 900.0


class FixtureBuilder(Protocol):
    def __call__(self, folder: Path, *, wrong_version: bool = False,
                 wrong_size: bool = False) -> Path:
        """Build a synthetic app fixture inside an empty folder."""


Runner = Callable[..., subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class SmokeCase:
    name: str
    wrong_version: bool = False
    wrong_size: bool = False
    failure_code: str | None = None


SMOKE_CASES = (
    SmokeCase("valid"),
    SmokeCase("wrong_version", wrong_version=True, failure_code="core_version"),
    SmokeCase("wrong_size", wrong_size=True, failure_code="installed_sizes"),
)


@dataclass(frozen=True)
class Context:
    root: Path
    run: Runner
    build: FixtureBuilder
    host: verify_offline_dmg.Host
    timeout_in_seconds: float = COMMAND_TIMEOUT_IN_SECONDS
    workspace_parent: Path | None = None


def default_context() -> Context:
    """Return the process context used by the command line entry point."""
    host = verify_offline_dmg.Host(platform.system(), platform.machine(),
                                   verify_offline_dmg.parse_macos_version(platform.mac_ver()[0]))
    return Context(ROOT, subprocess.run, build_fixture, host)


def host_problems(host: verify_offline_dmg.Host) -> list[str]:
    """Return every reason the host cannot run the smoke check."""
    problems: list[str] = []
    if host.system != "Darwin" or host.machine != "arm64":
        problems.append("this check requires an Apple Silicon Mac running macOS")
    if host.macos_version < verify_offline_dmg.MINIMUM_MACOS_VERSION:
        problems.append("this check requires macOS 14 or later")
    return problems


def _run_command(context: Context, command: Sequence[str],
                 environment: Mapping[str, str] | None
                 ) -> tuple[str | None, subprocess.CompletedProcess[str] | None]:
    arguments = list(command)
    try:
        completed = context.run(arguments, shell=False, check=False, capture_output=True, text=True,
                                env=None if environment is None else dict(environment),
                                timeout=context.timeout_in_seconds)
    except subprocess.TimeoutExpired:
        return f"timed out after {context.timeout_in_seconds:g} seconds: {shlex.join(arguments)}", None
    except OSError as error:
        return f"could not run {shlex.join(arguments)}: {error}", None

    return None, completed


def _command_failure(arguments: Sequence[str],
                     completed: subprocess.CompletedProcess[str]) -> str:
    detail = (completed.stderr or "").strip()
    suffix = f": {detail}" if detail else ""
    return f"{shlex.join(arguments)} failed with status {completed.returncode}{suffix}"


def _compile_harness(context: Context, workspace: Path, sources: Sequence[Path]) -> str | None:
    (workspace / verify_offline_dmg.MODULE_CACHE_NAME).mkdir(mode=DIRECTORY_MODE)
    command = verify_offline_dmg._compile_command(workspace, sources)
    problem, completed = _run_command(context, command, None)
    if problem is not None:
        return problem
    if completed is None:
        return "compilation produced no result"
    if completed.returncode != 0:
        return _command_failure(command, completed)

    return _validate_binary(workspace / verify_offline_dmg.BINARY_NAME, workspace)


def _validate_binary(binary: Path, workspace: Path) -> str | None:
    try:
        info = binary.lstat()
    except OSError:
        return f"the compiled verification tool was not created: {binary}"
    if not stat.S_ISREG(info.st_mode) or binary.resolve().parent != workspace.resolve():
        return f"unexpected path for the compiled verification tool: {binary}"

    return None


def _prepare_environment(case_root: Path) -> dict[str, str]:
    home = case_root / verify_offline_dmg.HOME_NAME
    temporary = case_root / verify_offline_dmg.TEMPORARY_NAME
    for folder in (home, temporary):
        folder.mkdir(mode=DIRECTORY_MODE)

    return {**verify_offline_dmg.HARNESS_ENVIRONMENT,
            "HOME": str(home), "TMPDIR": str(temporary)}


def _validate_app(app: Path, folder: Path) -> str | None:
    try:
        info = app.lstat()
    except OSError:
        return f"fixture did not create an app at {app}"
    if not stat.S_ISDIR(info.st_mode):
        return f"fixture app must be a real directory: {app}"
    try:
        app.resolve().relative_to(folder.resolve())
    except ValueError:
        return f"fixture app is outside its folder: {app}"

    return None


def _check_valid_result(completed: subprocess.CompletedProcess[str]
                        ) -> tuple[str | None, list[str]]:
    if completed.returncode != 0:
        detail = (completed.stderr or "").strip()
        suffix = f": {detail}" if detail else ""
        return f"valid fixture failed with status {completed.returncode}{suffix}", []
    metrics = verify_offline_dmg.verification_metrics(completed.stdout or "")
    if not metrics:
        return "valid fixture did not print all four metrics", []

    return None, metrics


def _check_mismatch_result(case: SmokeCase, completed: subprocess.CompletedProcess[str]
                           ) -> str | None:
    if completed.returncode == 0:
        return f"{case.name} fixture unexpectedly passed"
    prefix = "verification failed: "
    codes = [line[len(prefix):] for line in (completed.stderr or "").splitlines()
             if line.startswith(prefix)]
    if codes != [case.failure_code]:
        return f"{case.name} fixture failed with {codes}, expected {case.failure_code}"

    return None


def _check_case_result(case: SmokeCase, completed: subprocess.CompletedProcess[str]
                       ) -> tuple[str | None, list[str]]:
    if case.failure_code is None:
        problem, metrics = _check_valid_result(completed)
    else:
        problem, metrics = _check_mismatch_result(case, completed), []

    return None if problem is None else f"{case.name}: {problem}", metrics


def _run_case(context: Context, workspace: Path, case: SmokeCase) -> tuple[str | None, list[str]]:
    case_root = workspace / case.name
    case_root.mkdir(mode=DIRECTORY_MODE)
    fixture_folder = case_root / "fixture"
    fixture_folder.mkdir(mode=DIRECTORY_MODE)
    app = context.build(fixture_folder, wrong_version=case.wrong_version,
                        wrong_size=case.wrong_size)
    problem = _validate_app(app, fixture_folder)
    if problem is not None:
        return f"{case.name}: {problem}", []
    environment = _prepare_environment(case_root)
    binary = workspace / verify_offline_dmg.BINARY_NAME
    problem, completed = _run_command(context, [str(binary), str(app)], environment)
    if problem is not None:
        return f"{case.name}: {problem}", []
    if completed is None:
        return f"{case.name}: no result", []

    return _check_case_result(case, completed)


def _run_cases(context: Context, workspace: Path) -> tuple[list[str], list[str]]:
    problems: list[str] = []
    metrics: list[str] = []
    for case in SMOKE_CASES:
        problem, case_metrics = _run_case(context, workspace, case)
        if problem is not None:
            problems.append(problem)
        elif case.failure_code is None:
            metrics = case_metrics

    return problems, metrics


def report(problems: Sequence[str]) -> int:
    """Print every smoke check problem and return the failure status."""
    sys.stderr.write("".join(f"smoke-offline-setup: {problem}\n" for problem in problems))
    return 1


def main(argv: Sequence[str] | None = None, *, context: Context | None = None) -> int:
    """Run the offline setup smoke check command line entry point."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments:
        raise SystemExit("usage: python3 -m tools.checks.smoke_offline_setup")
    active = default_context() if context is None else context
    problems = host_problems(active.host)
    if problems:
        return report(problems)
    sources, source_problem = verify_offline_dmg._harness_sources(active.root)
    if source_problem is not None:
        return report([source_problem])

    with tempfile.TemporaryDirectory(prefix=WORKSPACE_PREFIX, dir=active.workspace_parent,
                                     ignore_cleanup_errors=True) as folder:
        workspace = Path(folder)
        compile_problem = _compile_harness(active, workspace, sources)
        if compile_problem is not None:
            return report([compile_problem])
        problems, metrics = _run_cases(active, workspace)
    if problems:
        return report(problems)
    print(*metrics, "offline setup smoke passed", sep="\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
