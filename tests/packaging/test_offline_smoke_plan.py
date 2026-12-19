from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest
import yaml

from tools.checks import smoke_offline_setup, verify_offline_dmg

METRICS = [
    "cold_pass_milliseconds=120",
    "second_pass_milliseconds=7",
    "total_bytes=5000",
    "installed_bytes=7000",
]
WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "swift.yml"


def make_metrics() -> str:
    """Return a complete set of harness metric lines."""
    return "\n".join(METRICS) + "\n"


@dataclass
class FakeFixtureBuilder:
    calls: list[tuple[Path, bool, bool]] = field(default_factory=list)

    def __call__(self, folder: Path, *, wrong_version: bool = False, wrong_size: bool = False) -> Path:
        assert folder.is_dir() and list(folder.iterdir()) == []
        self.calls.append((folder, wrong_version, wrong_size))
        app = folder / "Freefall.app"
        app.mkdir()
        return app


@dataclass
class FakeRunner:
    calls: list[tuple[list[str], dict[str, object]]] = field(default_factory=list)
    results: dict[str, tuple[int, str, str]] = field(default_factory=dict)
    compile_returncode: int = 0
    binary: Path | None = None

    def __call__(self, command: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        arguments = list(command)
        self.calls.append((arguments, dict(options)))
        if arguments[0] == verify_offline_dmg.SWIFTC:
            return self.handle_compile(arguments)
        if self.binary is not None and arguments[0] == str(self.binary):
            return self.handle_harness(arguments)
        return subprocess.CompletedProcess(arguments, 0, "", "")

    def handle_compile(self, arguments: list[str]) -> subprocess.CompletedProcess[str]:
        if self.compile_returncode != 0:
            return subprocess.CompletedProcess(arguments, self.compile_returncode, "", "compile failed")
        binary = Path(arguments[arguments.index("-o") + 1])
        binary.write_bytes(b"binary")
        if sys.platform != "win32":
            binary.chmod(0o700)
        self.binary = binary
        return subprocess.CompletedProcess(arguments, 0, "", "")

    def handle_harness(self, arguments: list[str]) -> subprocess.CompletedProcess[str]:
        case_name = Path(arguments[1]).parents[1].name
        returncode, stdout, stderr = self.results.get(case_name, (0, "", ""))
        return subprocess.CompletedProcess(arguments, returncode, stdout, stderr)


def make_context(
    tmp_path: Path,
    runner: FakeRunner | None = None,
    host: verify_offline_dmg.Host | None = None,
) -> tuple[smoke_offline_setup.Context, FakeRunner, FakeFixtureBuilder]:
    root = tmp_path / "checkout"
    sources = root / verify_offline_dmg.SETUP_SOURCE_DIRECTORY
    sources.mkdir(parents=True)
    (sources / "B.swift").write_text("", encoding="utf-8")
    (sources / "A.swift").write_text("", encoding="utf-8")
    harness = root / verify_offline_dmg.HARNESS_SOURCE
    harness.parent.mkdir(parents=True)
    harness.write_text("", encoding="utf-8")
    parent = tmp_path / "scratch"
    parent.mkdir()
    active_runner = FakeRunner() if runner is None else runner
    active_runner.results.setdefault("valid", (0, make_metrics(), ""))
    active_runner.results.setdefault("wrong_version", (1, "", "verification failed: core_version\n"))
    active_runner.results.setdefault("wrong_size", (1, "", "verification failed: installed_sizes\n"))
    builder = FakeFixtureBuilder()
    active_host = verify_offline_dmg.Host("Darwin", "arm64", (14, 6)) if host is None else host
    context = smoke_offline_setup.Context(root, active_runner, builder, active_host, workspace_parent=parent)
    return context, active_runner, builder


def test_smoke_compiles_checkout_harness_and_runs_three_fresh_offline_cases(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    context, runner, builder = make_context(tmp_path)

    assert smoke_offline_setup.main([], context=context) == 0
    assert "offline setup smoke passed" in capsys.readouterr().out
    compile_command, compile_options = runner.calls[0]
    workspace = Path(compile_command[compile_command.index("-module-cache-path") + 1]).parent
    sources = sorted((context.root / verify_offline_dmg.SETUP_SOURCE_DIRECTORY).glob("*.swift"))
    assert compile_command == verify_offline_dmg._compile_command(
        workspace, [*sources, context.root / verify_offline_dmg.HARNESS_SOURCE]
    )
    assert compile_options["shell"] is False and compile_options["env"] is None
    assert [(call[1], call[2]) for call in builder.calls] == [(False, False), (True, False), (False, True)]
    harness_calls = runner.calls[1:]
    assert len(harness_calls) == 3
    homes: list[str] = []
    for (arguments, options), (folder, _, _) in zip(harness_calls, builder.calls):
        assert arguments[0] == str(runner.binary)
        assert arguments[1] == str(folder / "Freefall.app")
        environment = options["env"]
        assert environment == {
            **verify_offline_dmg.HARNESS_ENVIRONMENT,
            "HOME": str(folder.parent / verify_offline_dmg.HOME_NAME),
            "TMPDIR": str(folder.parent / verify_offline_dmg.TEMPORARY_NAME),
        }
        assert options["shell"] is False and float(str(options["timeout"])) > 0
        homes.append(environment["HOME"])
    assert len(set(homes)) == 3
    assert list(context.workspace_parent.iterdir()) == []


@pytest.mark.parametrize(("result", "message"), [
    ((1, "", "verification failed: unexpected\n"), "failed with status 1"),
    ((0, "\n".join(METRICS[:-1]) + "\n", ""), "metrics"),
])
def test_valid_fixture_requires_zero_exit_and_all_metrics(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
    result: tuple[int, str, str], message: str
) -> None:
    runner = FakeRunner(results={"valid": result})
    context, runner, _ = make_context(tmp_path, runner=runner)

    assert smoke_offline_setup.main([], context=context) == 1
    assert message in capsys.readouterr().err
    assert list(context.workspace_parent.iterdir()) == []


@pytest.mark.parametrize(("case_name", "result", "expected"), [
    ("wrong_version", (0, "", ""), "unexpectedly passed"),
    ("wrong_version", (1, "", "verification failed: installed_sizes\n"), "core_version"),
    ("wrong_size", (0, "", ""), "unexpectedly passed"),
    ("wrong_size", (1, "", "verification failed: core_version\n"), "installed_sizes"),
])
def test_mismatched_fixtures_must_fail_with_the_expected_diagnostic(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], case_name: str,
    result: tuple[int, str, str], expected: str
) -> None:
    runner = FakeRunner(results={case_name: result})
    context, runner, _ = make_context(tmp_path, runner=runner)

    assert smoke_offline_setup.main([], context=context) == 1
    assert expected in capsys.readouterr().err


def test_compile_failure_reports_status_and_runs_no_cases(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runner = FakeRunner(compile_returncode=7)
    context, runner, builder = make_context(tmp_path, runner=runner)

    assert smoke_offline_setup.main([], context=context) == 1
    error = capsys.readouterr().err
    assert "failed with status 7" in error and "compile failed" in error
    assert builder.calls == [] and len(runner.calls) == 1
    assert list(context.workspace_parent.iterdir()) == []


@pytest.mark.parametrize(("host", "message"), [
    (verify_offline_dmg.Host("Linux", "x86_64", (14, 0)), "Apple Silicon"),
    (verify_offline_dmg.Host("Darwin", "x86_64", (14, 6)), "Apple Silicon"),
    (verify_offline_dmg.Host("Darwin", "arm64", (13, 6)), "macOS 14"),
])
def test_unsupported_host_is_rejected_before_any_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
    host: verify_offline_dmg.Host, message: str
) -> None:
    context, runner, builder = make_context(tmp_path, host=host)

    assert smoke_offline_setup.main([], context=context) == 1
    assert message in capsys.readouterr().err
    assert runner.calls == [] and builder.calls == []


def test_swift_workflow_runs_the_smoke_once_on_the_release_configuration() -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = workflow["jobs"]["test"]["steps"]
    smoke = [step for step in steps if "tools.checks.smoke_offline_setup" in str(step.get("run", ""))]

    assert len(smoke) == 1
    assert smoke[0]["if"] == "matrix.mode == 'production-release'"
    assert smoke[0]["working-directory"] == "."
    assert smoke[0]["run"] == "python3 -m tools.checks.smoke_offline_setup"
    triggers = workflow["on"] if "on" in workflow else workflow[True]
    for event in ("push", "pull_request"):
        paths = triggers[event]["paths"]
        for script in ("tools/checks/VerifyOfflineSetup.swift", "tools/checks/offline_fixture.py",
                       "tools/checks/smoke_offline_setup.py", "tools/checks/verify_offline_dmg.py"):
            assert script in paths
