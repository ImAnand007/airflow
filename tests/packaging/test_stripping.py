from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tools.packaging import stripping

ROOT = Path(__file__).resolve().parents[2]
BUILDER = Path("/Users/somebody/airflow")
SYMBOLS = f"\x00{BUILDER}/clients/macos/Sources/Airflow/main.swift\x00".encode()
RELEASE_FILES = ("data/model_menu.json", "NOTICE", "LICENSE", "clients/macos/Resources/AppIcon.icns",
                 "clients/macos/Resources/Providers/one.png", "clients/macos/Resources/Fonts/one.ttf",
                 "clients/macos/Resources/Onboarding/one.png")


class FakeStrip:
    """Takes the symbols of the linker out, as the system's tool does, and leaves what the code itself holds."""

    def __init__(self) -> None:
        self.commands: list[list[str]] = []

    def __call__(self, command: list[str], check: bool) -> None:
        self.commands.append(command)
        program = Path(command[-1])
        program.write_bytes(program.read_bytes().replace(SYMBOLS, b""))


def test_the_program_forgets_the_files_it_was_built_from(tmp_path: Path) -> None:
    program = tmp_path / "Airflow"
    program.write_bytes(b"code" + SYMBOLS)
    strip = FakeStrip()

    stripping.erase_builder(program, [BUILDER], strip)

    assert program.read_bytes() == b"code"
    assert strip.commands == [["/usr/bin/strip", "-S", str(program)]]


def test_a_program_whose_code_names_the_builders_folder_is_refused(tmp_path: Path) -> None:
    program = tmp_path / "Airflow"
    program.write_bytes(f"\xff{BUILDER}/data\x00".encode("latin-1"))

    with pytest.raises(RuntimeError, match="Airflow still names"):
        stripping.erase_builder(program, [BUILDER], FakeStrip())


def write_program(path: Path, contents: str) -> None:
    path.write_text(f"#!/bin/sh\n{contents}\n")
    path.chmod(0o755)


@pytest.mark.skipif(os.name == "nt", reason="the build script needs a shell")
def test_the_released_app_is_cleaned_before_it_is_signed(tmp_path: Path) -> None:
    for name in RELEASE_FILES:
        file = tmp_path / "checkout" / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("x")
    script = tmp_path / "checkout" / "clients/macos/scripts/build-app.sh"
    script.parent.mkdir(parents=True)
    shutil.copy2(ROOT / "clients/macos/scripts/build-app.sh", script)
    commands, called = tmp_path / "commands", tmp_path / "called"
    commands.mkdir()
    (commands / "Airflow").write_text("built")
    write_program(commands / "swift", f'case "$*" in *--show-bin-path*) echo "{commands}" ;; esac')
    write_program(commands / "python3", f'echo "$1" >> "{called}"')

    subprocess.run(["sh", str(script)], check=True, env={**os.environ, "PATH": f"{commands}:{os.environ['PATH']}"})

    assert called.read_text().split() == ["../../tools/packaging/stripping.py", "../../tools/packaging/signing.py"]
