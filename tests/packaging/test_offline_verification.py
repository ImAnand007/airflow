from __future__ import annotations

import shlex
import stat
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from tools.checks import verify_offline_dmg


@dataclass
class FakeTools:
    calls: list[list[str]] = field(default_factory=list)
    options: list[dict[str, object]] = field(default_factory=list)
    refuse_contains: str = ""
    timeout_contains: str = ""
    oserror_contains: str = ""
    detach_fails: bool = False
    app_symlink: bool = False
    create_binary: bool = True
    harness_fails: bool = False
    mountpoint: Path | None = None
    workspace: Path | None = None
    workspace_mode: int = 0
    binary: Path | None = None

    def __call__(self, command: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(command))
        self.options.append(dict(options))
        joined = " ".join(command)
        if self.oserror_contains and self.oserror_contains in joined:
            raise FileNotFoundError(2, "missing tool", command[0])
        if self.timeout_contains and self.timeout_contains in joined:
            raise subprocess.TimeoutExpired(command, float(str(options["timeout"])))
        if self.refuse_contains and self.refuse_contains in joined:
            return subprocess.CompletedProcess(command, 7, "", "refused by test")
        if self.binary is not None and command[0] == str(self.binary):
            if self.harness_fails:
                return subprocess.CompletedProcess(command, 1, "", "harness failed")
            return subprocess.CompletedProcess(command, 0, "", "")
        if command[:2] == [verify_offline_dmg.HDIUTIL, "attach"]:
            self.prepare_mount(command)
        elif command[:2] == [verify_offline_dmg.HDIUTIL, "detach"] and self.detach_fails:
            return subprocess.CompletedProcess(command, 1, "", "busy")
        elif command[0] == verify_offline_dmg.SWIFTC and self.create_binary:
            binary = Path(command[command.index("-o") + 1])
            binary.write_bytes(b"binary")
            if sys.platform != "win32": binary.chmod(0o700)
            self.binary = binary
        return subprocess.CompletedProcess(command, 0, "", "")

    def prepare_mount(self, command: list[str]) -> None:
        mountpoint = Path(command[command.index("-mountpoint") + 1])
        self.mountpoint = mountpoint
        self.workspace = mountpoint.parent
        if sys.platform != "win32": self.workspace_mode = stat.S_IMODE(self.workspace.stat().st_mode)
        app = mountpoint / verify_offline_dmg.APP_NAME
        if self.app_symlink:
            outside = self.workspace / "outside"
            outside.mkdir()
            app.symlink_to(outside, target_is_directory=True)
        else:
            app.mkdir()
            (mountpoint / "keep.txt").write_text("mounted", encoding="utf-8")


def make_context(tmp_path: Path, fake: FakeTools | None = None, *, image: Path | None = None,
                 host: verify_offline_dmg.Host | None = None,
                 environment: dict[str, str] | None = None) -> tuple[verify_offline_dmg.Context, FakeTools, Path]:
    root = tmp_path / "checkout"
    sources = root / verify_offline_dmg.SETUP_SOURCE_DIRECTORY
    sources.mkdir(parents=True, exist_ok=True)
    (sources / "B.swift").write_text("", encoding="utf-8")
    (sources / "A.swift").write_text("", encoding="utf-8")
    harness = root / verify_offline_dmg.HARNESS_SOURCE
    harness.parent.mkdir(parents=True, exist_ok=True)
    harness.write_text("", encoding="utf-8")
    if image is None:
        image = tmp_path / "Freefall-0.2.0-offline.dmg"
        image.write_bytes(b"disk image")
    parent = tmp_path / "scratch"
    parent.mkdir(exist_ok=True)
    tools = FakeTools() if fake is None else fake
    active_host = verify_offline_dmg.Host("Darwin", "arm64", (14, 6)) if host is None else host
    active_environment = {"IMAGE": str(image)} if environment is None else environment
    context = verify_offline_dmg.Context(root, active_environment, tools, active_host, workspace_parent=parent)
    return context, tools, image


def test_successful_verification_runs_exact_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    context, tools, image = make_context(tmp_path)

    assert verify_offline_dmg.main([], context=context) == 0
    assert f"verified offline image: {image}" in capsys.readouterr().out
    mountpoint = tools.mountpoint
    assert mountpoint is not None and tools.workspace is not None
    app = mountpoint / verify_offline_dmg.APP_NAME
    sources = sorted((context.root / verify_offline_dmg.SETUP_SOURCE_DIRECTORY).glob("*.swift"))
    compile_command = tools.calls[3]
    assert tools.calls[0] == [verify_offline_dmg.HDIUTIL, "verify", str(image)]
    assert tools.calls[1] == [verify_offline_dmg.HDIUTIL, "attach", str(image), "-readonly",
                              "-nobrowse", "-noautoopen", "-mountpoint", str(mountpoint)]
    assert tools.calls[2] == [verify_offline_dmg.CODESIGN, "--verify", "--strict", str(app)]
    assert compile_command[:10] == [verify_offline_dmg.SWIFTC, "-swift-version", "6", "-parse-as-library",
                                   "-package-name", "Freefall", "-module-cache-path",
                                   str(tools.workspace / verify_offline_dmg.MODULE_CACHE_NAME),
                                   "-target", "arm64-apple-macos14.0"]
    assert compile_command[10:-2] == [str(path) for path in sources] + [
        str(context.root / verify_offline_dmg.HARNESS_SOURCE)]
    assert compile_command[-2:] == ["-o", str(tools.workspace / verify_offline_dmg.BINARY_NAME)]
    assert tools.calls[4] == [str(tools.workspace / verify_offline_dmg.BINARY_NAME), str(app)]
    assert tools.calls[5] == [verify_offline_dmg.HDIUTIL, "detach", str(mountpoint)]
    assert not tools.workspace.exists() and list(context.workspace_parent.iterdir()) == []
    if sys.platform != "win32":
        assert tools.workspace_mode == 0o700


def test_harness_runs_with_restricted_offline_environment_and_no_shell(tmp_path: Path) -> None:
    context, tools, _ = make_context(tmp_path)

    assert verify_offline_dmg.main([], context=context) == 0
    assert all(options["shell"] is False and float(str(options["timeout"])) > 0 for options in tools.options)
    harness_environment = tools.options[4]["env"]
    assert harness_environment == {
        "FREEFALL_CLOUD": "0", "HF_HUB_OFFLINE": "1", "FREEFALL_MODELS_OFFLINE": "1",
        "HOME": str(tools.workspace / verify_offline_dmg.HOME_NAME),
        "TMPDIR": str(tools.workspace / verify_offline_dmg.TEMPORARY_NAME),
    }
    assert tools.options[0]["env"] is None
    flat = " ".join(" ".join(command) for command in tools.calls)
    assert "sudo" not in flat and "-force" not in flat
    assert all(command[0] != str(tools.mountpoint / verify_offline_dmg.APP_NAME) for command in tools.calls)


@pytest.mark.parametrize("environment", [{}, {"IMAGE": ""}, {"IMAGE": " "}])
def test_missing_image_variable_is_rejected_without_running_commands(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], environment: dict[str, str]
) -> None:
    context, tools, _ = make_context(tmp_path, environment=environment)

    assert verify_offline_dmg.main([], context=context) == 1
    assert "IMAGE is required" in capsys.readouterr().err
    assert tools.calls == []


def test_invalid_image_inputs_are_rejected_before_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    directory = tmp_path / "folder.dmg"
    directory.mkdir()
    for name, contents in (("image.txt", b"x"), ("empty.dmg", b"")):
        (tmp_path / name).write_bytes(contents)
    missing = tmp_path / "missing.dmg"
    images = [directory, tmp_path / "image.txt", tmp_path / "empty.dmg", missing]
    if sys.platform != "win32":
        target = tmp_path / "real.dmg"
        target.write_bytes(b"image")
        link = tmp_path / "link.dmg"
        link.symlink_to(target)
        images.append(link)
    for image in images:
        context, tools, _ = make_context(tmp_path, environment={"IMAGE": str(image)})
        assert verify_offline_dmg.main([], context=context) == 1
        assert tools.calls == []
    assert capsys.readouterr().err.count("verify-offline-dmg:") == len(images)


@pytest.mark.parametrize(("host", "message"), [
    (verify_offline_dmg.Host("Linux", "x86_64", (14, 0)), "Apple Silicon"),
    (verify_offline_dmg.Host("Darwin", "x86_64", (14, 6)), "Apple Silicon"),
    (verify_offline_dmg.Host("Darwin", "arm64", (13, 6)), "macOS 14"),
])
def test_unsupported_host_is_rejected_before_any_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], host: verify_offline_dmg.Host, message: str
) -> None:
    context, tools, _ = make_context(tmp_path, host=host)

    assert verify_offline_dmg.main([], context=context) == 1
    assert message in capsys.readouterr().err
    assert tools.calls == []


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_a_symlink_checkout_source_is_rejected_before_any_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    context, tools, _ = make_context(tmp_path)
    source = context.root / verify_offline_dmg.SETUP_SOURCE_DIRECTORY / "A.swift"
    outside = tmp_path / "outside.swift"
    outside.write_text("", encoding="utf-8")
    source.unlink()
    source.symlink_to(outside)

    assert verify_offline_dmg.main([], context=context) == 1
    assert "unexpected path" in capsys.readouterr().err
    assert tools.calls == []


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_a_symlink_mounted_app_is_rejected_and_the_image_is_detached(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    context, tools, _ = make_context(tmp_path, FakeTools(app_symlink=True))

    assert verify_offline_dmg.main([], context=context) == 1
    assert "unexpected path" in capsys.readouterr().err
    assert [command[0] for command in tools.calls] == [verify_offline_dmg.HDIUTIL] * 3
    assert tools.calls[-1][1] == "detach" and not tools.workspace.exists()


def test_a_failed_signature_check_detaches_and_removes_the_workspace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    context, tools, _ = make_context(tmp_path, FakeTools(refuse_contains="codesign"))

    assert verify_offline_dmg.main([], context=context) == 1
    error = capsys.readouterr().err
    assert "failed with status 7" in error and "refused by test" in error
    assert tools.calls[-1][1] == "detach" and not tools.workspace.exists()
    assert not any(command[0] == verify_offline_dmg.SWIFTC for command in tools.calls)


@pytest.mark.parametrize(("fake", "message", "call_count"), [
    (FakeTools(harness_fails=True), "harness failed", 6),
    (FakeTools(create_binary=False), "not created", 5),
])
def test_failed_harness_stages_detach_and_remove_the_workspace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], fake: FakeTools, message: str, call_count: int
) -> None:
    context, tools, _ = make_context(tmp_path, fake)

    assert verify_offline_dmg.main([], context=context) == 1
    assert message in capsys.readouterr().err
    assert tools.calls[-1][1] == "detach" and len(tools.calls) == call_count
    assert not tools.workspace.exists()


def test_a_failed_detach_keeps_the_workspace_and_reports_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    context, tools, _ = make_context(tmp_path, FakeTools(detach_fails=True))

    assert verify_offline_dmg.main([], context=context) == 1
    error = capsys.readouterr().err
    assert "busy" in error and "workspace kept" in error
    assert tools.workspace.exists()
    assert (tools.mountpoint / verify_offline_dmg.APP_NAME).is_dir()
    assert (tools.mountpoint / "keep.txt").read_text(encoding="utf-8") == "mounted"


def test_a_command_timeout_is_reported_and_cleans_up_unmounted_workspace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    context, tools, _ = make_context(tmp_path, FakeTools(timeout_contains="hdiutil verify"))

    assert verify_offline_dmg.main([], context=context) == 1
    assert "timed out" in capsys.readouterr().err
    assert len(tools.calls) == 1 and list(context.workspace_parent.iterdir()) == []


def test_a_missing_tool_is_reported_as_a_failure(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    context, tools, _ = make_context(tmp_path, FakeTools(oserror_contains="hdiutil verify"))

    assert verify_offline_dmg.main([], context=context) == 1
    assert "could not run" in capsys.readouterr().err
    assert len(tools.calls) == 1


def test_dry_run_prints_the_plan_without_running_or_creating_a_workspace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    context, tools, image = make_context(tmp_path)

    assert verify_offline_dmg.main(["--dry-run"], context=context) == 0
    output = capsys.readouterr().out
    planned = context.workspace_parent / verify_offline_dmg.PLAN_WORKSPACE_NAME
    commands = [shlex.split(line) for line in output.splitlines()[:6]]
    assert tools.calls == [] and list(context.workspace_parent.iterdir()) == []
    assert commands[0] == [verify_offline_dmg.HDIUTIL, "verify", str(image)]
    assert commands[1][1:4] == ["attach", str(image), "-readonly"]
    assert "-noautoopen" in commands[1] and commands[1][-1] == str(planned / verify_offline_dmg.MOUNT_NAME)
    assert commands[2][:3] == [verify_offline_dmg.CODESIGN, "--verify", "--strict"]
    assert commands[3][0] == verify_offline_dmg.SWIFTC and "-module-cache-path" in commands[3]
    assert commands[4] == [str(planned / verify_offline_dmg.BINARY_NAME),
                           str(planned / verify_offline_dmg.MOUNT_NAME / verify_offline_dmg.APP_NAME)]
    assert commands[5][1:] == ["detach", str(planned / verify_offline_dmg.MOUNT_NAME)]
    assert "FREEFALL_CLOUD=0" in output and "HF_HUB_OFFLINE=1" in output
    assert "FREEFALL_MODELS_OFFLINE=1" in output
    assert f"TMPDIR={shlex.quote(str(planned / verify_offline_dmg.TEMPORARY_NAME))}" in output


def test_make_target_uses_exported_image_without_shell_interpolation() -> None:
    makefile = (Path(__file__).resolve().parents[2] / "Makefile").read_text(encoding="utf-8")

    assert "verify-offline-dmg:" in makefile
    assert "python3 tools/checks/verify_offline_dmg.py" in makefile
    assert "$(IMAGE)" not in makefile and "$$IMAGE" not in makefile
