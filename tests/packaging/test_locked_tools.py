from __future__ import annotations

import re
import subprocess
import tomllib
from collections.abc import Sequence
from pathlib import Path

import pytest
import yaml

from tools.packaging import locked_tools

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
LOCK = ROOT / "uv.lock"
HASH_A = "sha256:" + "a" * 64
HASH_B = "sha256:" + "b" * 64
HASH_C = "sha256:" + "c" * 64
HASH_D = "sha256:" + "d" * 64


class FakeRunner:
    def __init__(self, fail_on: str = "", stderr: str = "") -> None:
        self.fail_on = fail_on
        self.stderr = stderr
        self.commands: list[list[str]] = []

    def __call__(self, command: Sequence[str], **_kwargs: object) -> subprocess.CompletedProcess:
        self.commands.append(list(command))
        returncode = 1 if self.fail_on and self.fail_on in " ".join(command) else 0
        error = self.stderr if returncode else ""
        return subprocess.CompletedProcess(list(command), returncode, "", error)


def _fake_lock(path: Path) -> Path:
    path.write_text(
        f'[[package]]\nname = "dmgbuild"\nversion = "2.0.0"\n'
        f'dependencies = [{{ name = "ds-store" }}, {{ name = "mac-alias" }}]\n'
        f'sdist = {{ hash = "{HASH_A}" }}\nwheels = [{{ hash = "{HASH_B}" }}]\n'
        f'[[package]]\nname = "ds-store"\nversion = "1.3.4"\n'
        f'dependencies = [{{ name = "mac-alias" }}]\nsdist = {{ hash = "{HASH_C}" }}\n'
        f'[[package]]\nname = "mac-alias"\nversion = "2.2.4"\nsdist = {{ hash = "{HASH_D}" }}\n'
        f'[[package]]\nname = "numpy"\nversion = "2.5.5"\nwheels = [{{ hash = "{HASH_A}" }}]\n'
        f'[[package]]\nname = "pillow"\nversion = "13.0.0"\nwheels = [{{ hash = "{HASH_A}" }}]\n'
        f'[[package]]\nname = "pyyaml"\nversion = "6.0.5"\nwheels = [{{ hash = "{HASH_A}" }}]\n',
        encoding="utf-8",
    )
    return path


def _jobs() -> dict[str, object]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]


def _runs() -> list[str]:
    return [str(step.get("run", "")) for job in _jobs().values() for step in job.get("steps", [])]


def test_the_lock_records_the_exact_tool_versions() -> None:
    packages = locked_tools.read_lock(LOCK).packages

    assert [packages[name].version for name in ("dmgbuild", "ds-store", "mac-alias")] == \
        ["2.0.0", "1.3.4", "2.2.4"]
    assert [packages[name].version for name in ("packaging", "pyyaml")] == ["26.4", "6.0.5"]
    assert [packages[name].version for name in ("pillow", "numpy")] == ["13.0.0", "2.5.5"]


def test_tool_environments_resolve_only_their_locked_packages() -> None:
    lock = locked_tools.read_lock(LOCK)
    resolved = {
        environment: {package.name for package in locked_tools.resolve_environment(lock, environment)}
        for environment in locked_tools.TOOL_ENVIRONMENTS
    }
    runtime_dependencies = {
        "torch", "transformers", "mlx", "mlx-lm", "mlx-audio", "huggingface-hub",
        "httpx", "sounddevice", "soundfile", "safetensors", "pyobjc-core",
    }

    assert resolved["preflight"] == {"pyyaml"}
    assert resolved["runtime"] == resolved["manifest"] == {"packaging", "pyyaml"}
    assert resolved["dmg"] == {"dmgbuild", "ds-store", "mac-alias", "pillow", "numpy"}
    assert all(not names & runtime_dependencies for names in resolved.values())


def test_transitive_dependencies_are_included_from_the_lock(tmp_path: Path) -> None:
    lock = locked_tools.read_lock(_fake_lock(tmp_path / "uv.lock"))

    packages = locked_tools.resolve_environment(lock, "dmg")

    assert [package.name for package in packages] == ["dmgbuild", "ds-store", "mac-alias", "numpy", "pillow"]
    assert all(package.hashes for package in packages)


def test_requirements_pin_the_locked_version_and_every_hash(tmp_path: Path) -> None:
    lock = locked_tools.read_lock(_fake_lock(tmp_path / "uv.lock"))

    text = locked_tools.render_requirements(locked_tools.resolve_environment(lock, "dmg"))

    assert "dmgbuild==2.0.0 \\\n" in text and "ds-store==1.3.4 \\\n" in text
    assert f"--hash={HASH_A}" in text and f"--hash={HASH_B}" in text
    assert f"--hash={HASH_C}" in text and f"--hash={HASH_D}" in text


def test_requirements_cover_macos_and_linux_native_wheels() -> None:
    document = tomllib.loads(LOCK.read_text(encoding="utf-8"))
    entries = {entry["name"]: entry for entry in document["package"]}
    text = locked_tools.render_requirements(
        locked_tools.resolve_environment(locked_tools.read_lock(LOCK), "dmg")
    )

    for name in ("pillow", "numpy"):
        wheels = entries[name]["wheels"]
        macos = next(wheel["hash"] for wheel in wheels
                     if "cp312" in wheel["url"] and "macosx_11_0_arm64" in wheel["url"])
        ubuntu = next(wheel["hash"] for wheel in wheels
                      if "cp312" in wheel["url"] and "manylinux" in wheel["url"] and "x86_64" in wheel["url"])
        assert f"--hash={macos}" in text and f"--hash={ubuntu}" in text


def test_missing_lock_is_refused_before_any_command_runs(tmp_path: Path) -> None:
    runner = FakeRunner()
    request = locked_tools.PreparationRequest("preflight", tmp_path / "tools", lock_path=tmp_path / "missing")

    with pytest.raises(locked_tools.LockedToolsError, match="missing"):
        locked_tools.prepare_environment(request, run=runner)

    assert runner.commands == []


def test_a_package_absent_from_the_lock_is_refused(tmp_path: Path) -> None:
    lock = locked_tools.read_lock(_fake_lock(tmp_path / "uv.lock"))

    with pytest.raises(locked_tools.LockedToolsError, match="packaging is not in uv.lock"):
        locked_tools.resolve_environment(lock, "runtime")


def test_a_package_without_hashes_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "uv.lock"
    path.write_text('[[package]]\nname = "pyyaml"\nversion = "6.0.5"\n', encoding="utf-8")

    with pytest.raises(locked_tools.LockedToolsError, match="no hashes"):
        locked_tools.resolve_environment(locked_tools.read_lock(path), "preflight")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("not toml [", "not valid TOML"),
        ("version = 1\n", "lists no packages"),
        ('[[package]]\nname = "pyyaml"\nversion = "6.0.5"\n'
         '[[package]]\nname = "pyyaml"\nversion = "6.0.4"\n', "more than once"),
        ('[[package]]\nname = "pyyaml"\nversion = "6.0.5"\nsdist = { hash = "md5:abc" }\n', "sha256"),
        ('[[package]]\nname = "pyyaml\\n--index-url"\nversion = "6.0.5"\n', "invalid name"),
    ],
)
def test_a_malformed_lock_is_refused(tmp_path: Path, text: str, message: str) -> None:
    path = tmp_path / "uv.lock"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(locked_tools.LockedToolsError, match=message):
        locked_tools.read_lock(path)


def test_preparing_an_environment_uses_an_isolated_python_312_venv(tmp_path: Path) -> None:
    venv = tmp_path / "tools" / "dmg"
    runner = FakeRunner()
    request = locked_tools.PreparationRequest("dmg", venv, lock_path=_fake_lock(tmp_path / "uv.lock"))

    interpreter = locked_tools.prepare_environment(request, run=runner)

    requirements = venv.with_name("dmg.requirements.txt")
    assert interpreter == venv / "bin" / "python"
    assert runner.commands == [
        ["uv", "venv", "--python", "3.12", str(venv)],
        ["uv", "pip", "install", "--python", str(interpreter),
         "--require-hashes", "--no-deps", "--only-binary", ":all:", "-r", str(requirements)],
    ]
    text = requirements.read_text(encoding="utf-8")
    assert "dmgbuild==2.0.0" in text and "mac-alias==2.2.4" in text


def test_preparing_refuses_an_interpreter_other_than_312(tmp_path: Path) -> None:
    runner = FakeRunner()
    request = locked_tools.PreparationRequest(
        "preflight", tmp_path / "tools", lock_path=_fake_lock(tmp_path / "uv.lock"), python_version="3.13"
    )

    with pytest.raises(locked_tools.LockedToolsError, match="Python 3.12"):
        locked_tools.prepare_environment(request, run=runner)

    assert runner.commands == []


def test_preparing_refuses_the_project_virtual_environment(tmp_path: Path) -> None:
    runner = FakeRunner()
    request = locked_tools.PreparationRequest(
        "preflight", locked_tools.ROOT / ".venv", lock_path=_fake_lock(tmp_path / "uv.lock")
    )

    with pytest.raises(locked_tools.LockedToolsError, match=r"\.venv"):
        locked_tools.prepare_environment(request, run=runner)

    assert runner.commands == []


def test_a_failed_uv_install_is_reported(tmp_path: Path) -> None:
    runner = FakeRunner(fail_on="pip install", stderr="the wheel was refused")
    request = locked_tools.PreparationRequest(
        "preflight", tmp_path / "tools", lock_path=_fake_lock(tmp_path / "uv.lock")
    )

    with pytest.raises(locked_tools.LockedToolsError, match="the wheel was refused"):
        locked_tools.prepare_environment(request, run=runner)

    assert len(runner.commands) == 2


def test_main_reports_a_missing_lock_as_a_workflow_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["--environment", "preflight", "--venv", str(tmp_path / "tools"),
                 "--lock", str(tmp_path / "missing.lock")]

    code = locked_tools.main(arguments, run=FakeRunner())

    assert code == 1 and capsys.readouterr().err.startswith("::error::")


def test_main_prepares_the_environment_and_prints_its_python(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    venv = tmp_path / "tools" / "dmg"
    arguments = ["--environment", "dmg", "--venv", str(venv),
                 "--lock", str(_fake_lock(tmp_path / "uv.lock"))]

    code = locked_tools.main(arguments, run=FakeRunner())

    assert code == 0 and capsys.readouterr().out.strip() == str(venv / "bin" / "python")
    assert venv.with_name("dmg.requirements.txt").is_file()


def test_the_release_workflow_prepares_locked_tools_before_signing() -> None:
    jobs = _jobs()
    runs = _runs()
    uv_runs = [run for run in runs if "uv run" in run]

    assert re.search(r"(?<![\w-])--with(?![\w-])", "\n".join(runs)) is None
    assert len(uv_runs) >= 5
    assert all("--no-project" in run and "--python 3.12" in run for run in uv_runs)

    used: set[str] = set()
    for run in runs:
        if "locked_tools.py" not in run:
            continue
        environment = next(name for name in locked_tools.TOOL_ENVIRONMENTS
                           if f"--environment {name}" in run)
        assert "--python 3.12" in run
        assert f'--venv "$RUNNER_TEMP/freefall-tools/{environment}"' in run
        used.add(environment)
    assert used == set(locked_tools.TOOL_ENVIRONMENTS)

    for name in ("engine", "app"):
        steps = jobs[name]["steps"]
        prepared = next(index for index, step in enumerate(steps)
                        if "locked_tools.py" in str(step.get("run", "")))
        signing = next(index for index, step in enumerate(steps)
                       if step.get("uses") == "./.github/actions/signing")
        assert prepared < signing


def test_every_packaging_step_uses_its_prepared_environment_and_flags() -> None:
    runs = _runs()
    expected = {
        "preflight.py": "preflight",
        "build_runtime.py": "runtime",
        "build_core.py": "runtime",
        "build_dmg.py": "dmg",
        "build_manifest.py": "manifest",
    }
    for run in runs:
        for script, environment in expected.items():
            if script in run:
                assert f"$RUNNER_TEMP/freefall-tools/{environment}/bin/python" in run

    joined = "\n".join(runs)
    assert "build_runtime.py --python 3.12 --key" in joined
    assert "build_runtime.py --python 3.12 --out dist --prepare" in joined
    assert "build_runtime.py --python 3.12 --out dist --package" in joined
    assert 'build_core.py --out dist --release "$VERSION" --runtime dist/runtime' in joined
    assert "tools/packaging/build_dmg.py" in joined and "--setup-url" in joined
    assert 'build_manifest.py --folder dist --release "$VERSION"' in joined
    assert 'verification.py --folder dist --release "$VERSION" --require-signed' in joined
