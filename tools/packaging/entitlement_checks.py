from __future__ import annotations

import os
import plistlib
import re
import shlex
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from xml.parsers.expat import ExpatError

from tools.packaging.runtime_archive import RuntimeBinary

APP_NAME = "Freefall.app"
CODESIGN = "/usr/bin/codesign"
PACKAGING = os.path.dirname(os.path.abspath(__file__))
APP_ENTITLEMENTS = os.path.join(PACKAGING, "app.entitlements")
RUNTIME_ENTITLEMENTS = os.path.join(PACKAGING, "runtime.entitlements")
HARDENED_RUNTIME_FLAG = 0x10000
FLAGS_PATTERN = re.compile(r"\bflags=0x([0-9a-fA-F]+)(?:\(([^)]*)\))?")
INTERPRETER_PATTERN = re.compile(r"bin/python(?:3(?:\.\d+)?)?\Z")
Runner = Callable[..., subprocess.CompletedProcess]


@dataclass(frozen=True)
class SignedBinary:
    label: str
    path: str
    description: str


def is_main_interpreter(name: str) -> bool:
    """Whether a runtime archive member is the standalone Python interpreter."""
    return INTERPRETER_PATTERN.fullmatch(name) is not None


def missing_interpreter_problems(binaries: Sequence[RuntimeBinary]) -> list[str]:
    """Whether the runtime archive holds a main interpreter to verify."""
    if any(is_main_interpreter(binary.name) for binary in binaries):
        return []

    return ["the runtime archive holds no main interpreter to verify"]


def app_problems(app: str, description: str, runner: Runner) -> list[str]:
    """Whether the signed app has the hardened runtime and its required entitlements."""
    binary = SignedBinary(f"the app ({APP_NAME})", app, description)

    return binary_problems(binary, APP_ENTITLEMENTS, runner)


def runtime_problems(binary: RuntimeBinary, description: str, runner: Runner) -> list[str]:
    """Whether the main runtime interpreter has the hardened runtime and required entitlements."""
    if not is_main_interpreter(binary.name):
        return []

    label = f"runtime binary {binary.name} (the main interpreter)"
    signed = SignedBinary(label, binary.path, description)

    return binary_problems(signed, RUNTIME_ENTITLEMENTS, runner)


def binary_problems(binary: SignedBinary, required_path: str, runner: Runner) -> list[str]:
    """Whether a signed binary has the hardened runtime and the entitlements in a plist file."""
    problems = hardened_runtime_problems(binary.label, binary.description)
    required, required_problems = read_required_entitlements(required_path)
    if required_problems:
        return problems + required_problems

    problems.extend(entitlement_problems(binary, required, runner))
    return problems


def hardened_runtime_problems(label: str, description: str) -> list[str]:
    """Whether codesign reports the hardened runtime flag for a signed binary."""
    flags = FLAGS_PATTERN.findall(description)
    if not flags or not all(_has_runtime_flag(value, names) for value, names in flags):
        return [f"{label} is not signed with the hardened runtime"]

    return []


def _has_runtime_flag(value: str, names: str) -> bool:
    if int(value, 16) & HARDENED_RUNTIME_FLAG:
        return True
    return "runtime" in names.split(",")


def read_required_entitlements(path: str) -> tuple[dict[str, object], list[str]]:
    """The entitlements a signed binary must carry, read from the packaging plist."""
    try:
        with open(path, "rb") as file:
            loaded = plistlib.load(file)
    except (OSError, ValueError, ExpatError) as error:
        return {}, [f"the required entitlements {path} cannot be read: {error}"]

    if not isinstance(loaded, dict):
        return {}, [f"the required entitlements {path} are not a dictionary"]

    return loaded, []


def entitlement_problems(binary: SignedBinary, required: Mapping[str, object],
                        runner: Runner) -> list[str]:
    """Whether a signed binary carries every required entitlement."""
    command = [CODESIGN, "-d", "--entitlements", ":-", binary.path]
    result = runner(command, capture_output=True, text=True)
    if result.returncode != 0:
        return [f"{binary.label} entitlements could not be read: {failed_command(command, result)}"]

    entitlements, parse_problems = parse_entitlements(binary.label, result.stdout)
    if parse_problems:
        return parse_problems

    return missing_entitlement_problems(binary.label, entitlements, required)


def parse_entitlements(label: str, output: str | bytes | None) -> tuple[dict[str, object], list[str]]:
    """Parse the XML plist codesign printed, rejecting anything that is not a dictionary."""
    data = output.encode("utf-8") if isinstance(output, str) else (output or b"")
    if not data.strip():
        return {}, [f"{label} has no entitlements"]

    try:
        loaded = plistlib.loads(data)
    except (ValueError, ExpatError) as error:
        return {}, [f"{label} entitlements are invalid: {error}"]

    if not isinstance(loaded, dict):
        return {}, [f"{label} entitlements are not a dictionary"]

    return loaded, []


def missing_entitlement_problems(label: str, entitlements: Mapping[str, object],
                                 required: Mapping[str, object]) -> list[str]:
    """Every required entitlement that is absent or has a different value."""
    problems: list[str] = []
    for key, expected in required.items():
        if key not in entitlements:
            problems.append(f"{label} is missing the required entitlement {key}")
        elif entitlements[key] != expected or (isinstance(expected, bool) and entitlements[key] is not expected):
            problems.append(f"{label} has the entitlement {key} set to {entitlements[key]!r}, not {expected!r}")

    return problems


def failed_command(command: Sequence[str], result: subprocess.CompletedProcess) -> str:
    """One refused command and the reason the tool gave."""
    detail = (result.stderr or result.stdout or "").strip()

    return f"{shlex.join(command)} failed: {detail}"
