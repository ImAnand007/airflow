from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from tools.checks import verify_offline_dmg

METRICS = [
    "cold_pass_milliseconds=4120",
    "second_pass_milliseconds=37",
    "total_bytes=123456789",
    "installed_bytes=987654321",
]


@dataclass
class FakeHarnessTools:
    harness_output: str = ""
    harness_returncode: int = 0
    harness_error: str = ""
    calls: list[list[str]] = field(default_factory=list)
    binary: Path | None = None
    mountpoint: Path | None = None
    is_mounted_flag: bool = False

    def is_mounted(self, path: Path) -> bool:
        return self.is_mounted_flag and path == self.mountpoint

    def __call__(self, command: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(command))
        if command[:2] == [verify_offline_dmg.HDIUTIL, "attach"]:
            self.mount(command)
        elif command[:2] == [verify_offline_dmg.HDIUTIL, "detach"]:
            self.is_mounted_flag = False
        elif command[0] == verify_offline_dmg.SWIFTC:
            self.binary = Path(command[command.index("-o") + 1])
            self.binary.write_bytes(b"binary")
            if sys.platform != "win32":
                self.binary.chmod(0o700)
        elif self.binary is not None and command[0] == str(self.binary):
            return subprocess.CompletedProcess(command, self.harness_returncode,
                                               self.harness_output, self.harness_error)
        return subprocess.CompletedProcess(command, 0, "", "")

    def mount(self, command: list[str]) -> None:
        self.mountpoint = Path(command[command.index("-mountpoint") + 1])
        (self.mountpoint / verify_offline_dmg.APP_NAME).mkdir()
        self.is_mounted_flag = True


def make_context(tmp_path: Path, tools: FakeHarnessTools) -> verify_offline_dmg.Context:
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


def test_successful_verification_forwards_exact_sanitized_metrics(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = "\n".join([
        "/Volumes/private-bundle/Freefall.app/Contents/Resources/model.bin",
        *METRICS,
        "bundle_path=/tmp/private-workspace",
    ]) + "\n"
    context = make_context(tmp_path, FakeHarnessTools(harness_output=output))

    assert verify_offline_dmg.main([], context=context) == 0

    captured = capsys.readouterr()
    assert captured.out.splitlines() == [*METRICS, f"verified offline image: {context.environment['IMAGE']}"]
    assert captured.err == ""
    assert "/Volumes/private-bundle" not in captured.out
    assert "/tmp/private-workspace" not in captured.out


def test_success_without_harness_metrics_is_preserved(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    context = make_context(tmp_path, FakeHarnessTools())

    assert verify_offline_dmg.main([], context=context) == 0

    captured = capsys.readouterr()
    assert captured.out.splitlines() == [f"verified offline image: {context.environment['IMAGE']}"]
    assert captured.err == ""


@pytest.mark.parametrize("output", [
    "\n".join(METRICS[:-1]),
    "\n".join([METRICS[0].split("=")[0] + "=/Users/private/model.bin", *METRICS[1:]]),
    "\n".join([*METRICS, METRICS[0]]),
    "\n".join([*METRICS[:-1], METRICS[3].split("=")[0] + "=" + "9" * 20]),
])
def test_malformed_or_untrusted_metric_output_is_not_forwarded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], output: str
) -> None:
    context = make_context(tmp_path, FakeHarnessTools(harness_output=output))

    assert verify_offline_dmg.main([], context=context) == 0

    captured = capsys.readouterr()
    assert captured.out.splitlines() == [f"verified offline image: {context.environment['IMAGE']}"]
    assert "/Users/private" not in captured.out


def test_failed_harness_does_not_print_untrusted_stdout_or_metric_values(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = "/Volumes/private-bundle/Freefall.app\n" + "\n".join(METRICS) + "\n"
    tools = FakeHarnessTools(harness_output=output, harness_returncode=7)
    context = make_context(tmp_path, tools)

    assert verify_offline_dmg.main([], context=context) == 1

    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert "failed with status 7" in captured.err
    assert "/Volumes/private-bundle" not in combined
    assert "cold_pass_milliseconds=4120" not in combined
