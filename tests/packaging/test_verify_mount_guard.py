from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from tools.checks import verify_offline_dmg


@dataclass
class FakeMountTools:
    calls: list[list[str]] = field(default_factory=list)
    mountpoint: Path | None = None
    workspace: Path | None = None
    attach_after_mount: str = "succeed"
    detach_behavior: str = "unmount"
    mounted: bool = False

    def is_mounted(self, path: Path) -> bool:
        return self.mounted and path == self.mountpoint

    def __call__(self, command: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(command))
        if command[:2] == [verify_offline_dmg.HDIUTIL, "attach"]:
            return self.handle_attach(command, options)
        if command[:2] == [verify_offline_dmg.HDIUTIL, "detach"]:
            return self.handle_detach(command)
        if command[0] == verify_offline_dmg.SWIFTC:
            self.write_binary(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    def handle_attach(self, command: list[str], options: dict[str, object]) -> subprocess.CompletedProcess[str]:
        self.prepare_mount(command)
        if self.attach_after_mount == "fail":
            return subprocess.CompletedProcess(command, 7, "", "partial attach")
        if self.attach_after_mount == "timeout":
            raise subprocess.TimeoutExpired(command, float(str(options["timeout"])))
        return subprocess.CompletedProcess(command, 0, "", "")

    def handle_detach(self, command: list[str]) -> subprocess.CompletedProcess[str]:
        if self.detach_behavior == "fail":
            return subprocess.CompletedProcess(command, 1, "", "busy")
        if self.detach_behavior == "unmount":
            self.mounted = False
        return subprocess.CompletedProcess(command, 0, "", "")

    def prepare_mount(self, command: list[str]) -> None:
        mountpoint = Path(command[command.index("-mountpoint") + 1])
        self.mountpoint = mountpoint
        self.workspace = mountpoint.parent
        (mountpoint / verify_offline_dmg.APP_NAME).mkdir()
        (mountpoint / "keep.txt").write_text("mounted", encoding="utf-8")
        self.mounted = True

    def write_binary(self, command: list[str]) -> None:
        binary = Path(command[command.index("-o") + 1])
        binary.write_bytes(b"binary")
        if sys.platform != "win32":
            binary.chmod(0o700)


def make_context(tmp_path: Path, tools: FakeMountTools) -> verify_offline_dmg.Context:
    root = tmp_path / "checkout"
    sources = root / verify_offline_dmg.SETUP_SOURCE_DIRECTORY
    sources.mkdir(parents=True)
    (sources / "A.swift").write_text("", encoding="utf-8")
    harness = root / verify_offline_dmg.HARNESS_SOURCE
    harness.parent.mkdir(parents=True)
    harness.write_text("", encoding="utf-8")
    image = tmp_path / "Freefall-0.2.0-offline.dmg"
    image.write_bytes(b"disk image")
    parent = tmp_path / "scratch"
    parent.mkdir()
    host = verify_offline_dmg.Host("Darwin", "arm64", (14, 6))
    return verify_offline_dmg.Context(
        root, {"IMAGE": str(image)}, tools, host, workspace_parent=parent, is_mounted=tools.is_mounted
    )


def assert_workspace_kept(tools: FakeMountTools) -> None:
    assert tools.workspace is not None and tools.mountpoint is not None
    assert tools.workspace.exists()
    assert (tools.mountpoint / verify_offline_dmg.APP_NAME).is_dir()
    assert (tools.mountpoint / "keep.txt").read_text(encoding="utf-8") == "mounted"


def test_partial_attach_failure_detaches_before_removing_the_workspace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tools = FakeMountTools(attach_after_mount="fail")
    context = make_context(tmp_path, tools)

    assert verify_offline_dmg.main([], context=context) == 1

    assert "partial attach" in capsys.readouterr().err
    assert [command[:2] for command in tools.calls] == [
        [verify_offline_dmg.HDIUTIL, "verify"],
        [verify_offline_dmg.HDIUTIL, "attach"],
        [verify_offline_dmg.HDIUTIL, "detach"],
    ]
    assert tools.workspace is not None and not tools.workspace.exists()


def test_attach_timeout_after_mounting_detaches_before_removing_the_workspace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tools = FakeMountTools(attach_after_mount="timeout")
    context = make_context(tmp_path, tools)

    assert verify_offline_dmg.main([], context=context) == 1

    assert "timed out" in capsys.readouterr().err
    assert tools.calls[-1][1] == "detach"
    assert tools.workspace is not None and not tools.workspace.exists()


def test_detach_reporting_success_while_still_mounted_keeps_the_workspace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tools = FakeMountTools(detach_behavior="still_mounted")
    context = make_context(tmp_path, tools)

    assert verify_offline_dmg.main([], context=context) == 1

    error = capsys.readouterr().err
    assert "still mounted" in error and "workspace kept" in error
    assert tools.calls[-1][1] == "detach"
    assert_workspace_kept(tools)


def test_partial_attach_failure_keeps_workspace_when_detach_reports_success_but_mount_remains(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tools = FakeMountTools(attach_after_mount="fail", detach_behavior="still_mounted")
    context = make_context(tmp_path, tools)

    assert verify_offline_dmg.main([], context=context) == 1

    error = capsys.readouterr().err
    assert "partial attach" in error and "still mounted" in error
    assert tools.calls[-1][1] == "detach"
    assert_workspace_kept(tools)


def test_partial_attach_failure_keeps_workspace_when_detach_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tools = FakeMountTools(attach_after_mount="fail", detach_behavior="fail")
    context = make_context(tmp_path, tools)

    assert verify_offline_dmg.main([], context=context) == 1

    error = capsys.readouterr().err
    assert "busy" in error and "workspace kept" in error
    assert tools.calls[-1][1] == "detach"
    assert_workspace_kept(tools)
