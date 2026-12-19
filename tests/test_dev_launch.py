from __future__ import annotations

import subprocess
from pathlib import Path

from tools.checks import dev_launch


class FakeRunner:
    def __init__(self, failures: dict[str, int] | None = None) -> None:
        self.failures = failures or {}
        self.calls: list[tuple[list[str], dict[str, object]]] = []

    def __call__(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        self.calls.append((list(command), dict(kwargs)))
        joined = " ".join(command)
        returncode = next((code for marker, code in self.failures.items() if marker in joined), 0)
        return subprocess.CompletedProcess(list(command), returncode, "", "")


def write_executable(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755)


def write_file(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")


def make_checkout(tmp_path: Path) -> Path:
    root = tmp_path / "checkout"
    write_executable(root / ".venv/bin/python")
    write_file(root / "runtime/server.py")
    write_file(root / "clients/macos/scripts/build-app.sh")
    return root


def make_app_binary(root: Path) -> Path:
    binary = root / "clients/macos/build/development/Freefall.app/Contents/MacOS/Freefall"
    write_executable(binary)
    return binary


def test_checkout_environment_sets_checkout_core_and_removes_setup_addresses() -> None:
    root = Path("/tmp/checkout")

    environment = dev_launch.checkout_environment(
        root,
        {"FREEFALL_SETUP_URL": "https://example.test/setup", "CHE_SETUP_URL": "https://example.test/old", "KEEP": "1"},
    )

    assert environment["FREEFALL_CORE_DIR"] == str(root)
    assert environment["FREEFALL_CORE_PYTHON"] == str(root / ".venv/bin/python")
    assert environment["KEEP"] == "1"
    assert "FREEFALL_SETUP_URL" not in environment and "CHE_SETUP_URL" not in environment


def test_build_plan_uses_the_development_bundle_direct_binary_and_ad_hoc_signing(tmp_path: Path) -> None:
    root = make_checkout(tmp_path)
    bundle = root / "clients/macos/build/development/Freefall.app"

    plan = dev_launch.build_plan(root, {})

    assert plan.build_command == (
        "sh",
        str(root / "clients/macos/scripts/build-app.sh"),
        "--defer-signing",
        "--development",
    )
    assert plan.sign_command == ("/usr/bin/codesign", "--force", "--sign", "-", str(bundle))
    assert plan.launch_command == (str(bundle / "Contents/MacOS/Freefall"),)
    assert plan.environment["FREEFALL_CORE_DIR"] == str(root.resolve())
    assert plan.environment["FREEFALL_CORE_PYTHON"] == str(root.resolve() / ".venv/bin/python")
    assert plan.missing_prerequisites == ()


def test_build_plan_never_uses_the_production_bundle_or_installed_paths(tmp_path: Path) -> None:
    root = make_checkout(tmp_path)

    plan = dev_launch.build_plan(root, {})

    commands = " ".join(plan.build_command + plan.sign_command + plan.launch_command)
    assert "build/Freefall.app" not in commands
    assert "Library/Application Support" not in commands
    for forbidden in ("open ", "osascript", "dmg", "rm ", "mv "):
        assert forbidden not in commands


def test_format_plan_reports_ready_with_only_the_checkout_core(tmp_path: Path) -> None:
    root = make_checkout(tmp_path)

    text = dev_launch.format_plan(dev_launch.build_plan(root, {}))

    assert "ready: development app uses only the checkout core" in text
    assert "installed core" not in text and "move it aside" not in text


def test_run_plan_refuses_missing_prerequisites_before_running_any_command(tmp_path: Path, capsys) -> None:
    plan = dev_launch.build_plan(tmp_path / "empty", {})
    runner = FakeRunner()

    code = dev_launch.run_plan(plan, runner)

    assert code == 1
    assert runner.calls == []
    assert "missing:" in capsys.readouterr().err


def test_run_plan_builds_signs_and_launches_the_direct_binary_with_environment(tmp_path: Path) -> None:
    root = make_checkout(tmp_path)
    make_app_binary(root)
    environment = {"FREEFALL_SETUP_URL": "https://example.test/setup", "HOME": "/tmp/home"}
    plan = dev_launch.build_plan(root, environment)
    runner = FakeRunner()

    code = dev_launch.run_plan(plan, runner)

    assert code == 0
    assert [call[0] for call in runner.calls] == [
        list(plan.build_command),
        list(plan.sign_command),
        list(plan.launch_command),
    ]
    launch_options = runner.calls[2][1]
    assert launch_options["env"] == plan.environment
    assert "FREEFALL_SETUP_URL" not in launch_options["env"]
    assert plan.environment["FREEFALL_CORE_DIR"] == str(root.resolve())


def test_run_plan_stops_when_the_build_fails(tmp_path: Path) -> None:
    root = make_checkout(tmp_path)
    plan = dev_launch.build_plan(root, {})
    runner = FakeRunner({"build-app.sh": 2})

    code = dev_launch.run_plan(plan, runner)

    assert code == 2
    assert len(runner.calls) == 1


def test_run_plan_stops_when_signing_fails(tmp_path: Path) -> None:
    root = make_checkout(tmp_path)
    make_app_binary(root)
    plan = dev_launch.build_plan(root, {})
    runner = FakeRunner({"codesign": 3})

    code = dev_launch.run_plan(plan, runner)

    assert code == 3
    assert len(runner.calls) == 2


def test_dry_run_prints_the_plan_without_running_any_command(tmp_path: Path, capsys) -> None:
    root = make_checkout(tmp_path)
    make_app_binary(root)
    runner = FakeRunner()
    context = dev_launch.LaunchContext(root, {}, runner)

    code = dev_launch.main(["--dry-run"], context)

    output = capsys.readouterr().out
    assert code == 0
    assert "build-app.sh --defer-signing --development" in output
    assert "build/development/Freefall.app" in output
    assert "setup downloads disabled" in output
    assert "ready: development app uses only the checkout core" in output
    assert runner.calls == []


def test_dry_run_reports_missing_prerequisites_and_still_does_not_run(tmp_path: Path, capsys) -> None:
    runner = FakeRunner()
    context = dev_launch.LaunchContext(tmp_path / "empty", {}, runner)

    code = dev_launch.main(["--dry-run"], context)

    output = capsys.readouterr().out
    assert code == 0
    assert "missing: checkout Python interpreter not found" in output
    assert runner.calls == []


def test_make_targets_expose_the_plan_and_dev_launch() -> None:
    makefile = (Path(__file__).resolve().parents[1] / "Makefile").read_text(encoding="utf-8")

    assert "app-plan:" in makefile
    assert "tools/checks/dev_launch.py --dry-run" in makefile
    assert "dev-app:" in makefile
    assert "tools/checks/dev_launch.py" in makefile
