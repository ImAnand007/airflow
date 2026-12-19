from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

ROOT = Path(__file__).resolve().parents[2]
LOCK_FILE = ROOT / "uv.lock"
TOOL_PYTHON = "3.12"
NAME_PATTERN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")
VERSION_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9.!+_-]*")
HASH_PATTERN = re.compile(r"sha256:[0-9a-f]{64}")
TOOL_ENVIRONMENTS: Mapping[str, tuple[str, ...]] = {
    "preflight": ("pyyaml",),
    "runtime": ("packaging", "pyyaml"),
    "dmg": ("dmgbuild", "ds-store", "mac-alias", "pillow", "numpy"),
    "manifest": ("packaging", "pyyaml"),
}
Runner = Callable[..., subprocess.CompletedProcess]


class LockedToolsError(ValueError):
    pass


@dataclass(frozen=True)
class LockedPackage:
    name: str
    version: str
    hashes: tuple[str, ...]
    dependencies: tuple[str, ...]


@dataclass(frozen=True)
class LockIndex:
    packages: Mapping[str, LockedPackage]


@dataclass(frozen=True)
class PreparationRequest:
    environment: str
    venv: Path
    lock_path: Path = LOCK_FILE
    python_version: str = TOOL_PYTHON


def canonicalize_name(name: str) -> str:
    """Normalize a package name the way the lock and the index compare names."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        raise LockedToolsError(f"{path} is missing or cannot be read") from error


def _validated_hash(value: object, name: str) -> str:
    if not isinstance(value, str) or HASH_PATTERN.fullmatch(value) is None:
        raise LockedToolsError(f"{name} has no valid sha256 hash in uv.lock")
    return value


def _package_hashes(entry: Mapping[str, object], name: str) -> tuple[str, ...]:
    hashes: set[str] = set()
    sdist = entry.get("sdist")

    if sdist is not None:
        if not isinstance(sdist, Mapping):
            raise LockedToolsError(f"{name} has a malformed source entry in uv.lock")
        hashes.add(_validated_hash(sdist.get("hash"), name))

    wheels = entry.get("wheels")
    if wheels is not None and not isinstance(wheels, list):
        raise LockedToolsError(f"{name} has a malformed wheel list in uv.lock")
    for wheel in wheels or []:
        if not isinstance(wheel, Mapping):
            raise LockedToolsError(f"{name} has a malformed wheel entry in uv.lock")
        hashes.add(_validated_hash(wheel.get("hash"), name))

    return tuple(sorted(hashes))


def _dependencies(entry: Mapping[str, object], name: str) -> tuple[str, ...]:
    dependencies = entry.get("dependencies") or []
    if not isinstance(dependencies, list):
        raise LockedToolsError(f"{name} has malformed dependencies in uv.lock")

    names: list[str] = []
    for dependency in dependencies:
        if not isinstance(dependency, Mapping) or not isinstance(dependency.get("name"), str):
            raise LockedToolsError(f"{name} has a malformed dependency in uv.lock")
        names.append(canonicalize_name(dependency["name"]))

    return tuple(names)


def _parse_package(entry: Mapping[str, object], path: Path) -> LockedPackage:
    name = entry.get("name")
    version = entry.get("version")

    if not isinstance(name, str) or NAME_PATTERN.fullmatch(name) is None:
        raise LockedToolsError(f"{path} has a package with an invalid name")
    if not isinstance(version, str) or VERSION_PATTERN.fullmatch(version) is None:
        raise LockedToolsError(f"{name} has an invalid version in {path}")

    return LockedPackage(
        name=canonicalize_name(name),
        version=version,
        hashes=_package_hashes(entry, name),
        dependencies=_dependencies(entry, name),
    )


def read_lock(path: Path = LOCK_FILE) -> LockIndex:
    """Read the exact package names, versions, dependencies and hashes from uv.lock."""
    text = _read_text(path)
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise LockedToolsError(f"{path} is not valid TOML: {error}") from error

    entries = document.get("package")
    if not isinstance(entries, list):
        raise LockedToolsError(f"{path} lists no packages")

    packages: dict[str, LockedPackage] = {}
    for entry in entries:
        if not isinstance(entry, Mapping):
            raise LockedToolsError(f"{path} has a malformed package entry")
        package = _parse_package(entry, path)
        if package.name in packages:
            raise LockedToolsError(f"{path} lists {package.name} more than once")
        packages[package.name] = package

    return LockIndex(packages)


def resolve_environment(lock: LockIndex, environment: str) -> tuple[LockedPackage, ...]:
    """Resolve one tool environment and every dependency its locked packages need."""
    requested = TOOL_ENVIRONMENTS.get(environment)
    if requested is None:
        raise LockedToolsError(f"Unknown tool environment: {environment}")

    pending = [canonicalize_name(name) for name in requested]
    resolved: dict[str, LockedPackage] = {}
    while pending:
        name = pending.pop()
        if name in resolved:
            continue
        package = lock.packages.get(name)
        if package is None:
            raise LockedToolsError(f"{name} is not in uv.lock")
        if not package.hashes:
            raise LockedToolsError(f"{name} has no hashes in uv.lock")
        resolved[name] = package
        pending.extend(package.dependencies)

    return tuple(resolved[name] for name in sorted(resolved))


def render_requirements(packages: Sequence[LockedPackage]) -> str:
    """Render pinned requirements with every matching lock hash."""
    blocks: list[str] = []
    for package in packages:
        hashes = " \\\n    ".join(f"--hash={hash_value}" for hash_value in package.hashes)
        blocks.append(f"{package.name}=={package.version} \\\n    {hashes}")

    return "\n".join(blocks) + "\n"


def write_requirements(packages: Sequence[LockedPackage], destination: Path) -> Path:
    """Write the pinned, hash-checked requirements file for one tool environment."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(render_requirements(packages), encoding="utf-8")

    return destination


def _run_tool_command(command: Sequence[str], run: Runner) -> None:
    completed = run(list(command), capture_output=True, text=True)
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()[-1200:]
        raise LockedToolsError(f"{command[0]} {command[1]} failed: {detail}")


def _validated_venv(venv: Path) -> Path:
    project_venv = (ROOT / ".venv").resolve()
    resolved = venv.expanduser().resolve()
    if resolved == project_venv or project_venv in resolved.parents:
        raise LockedToolsError("The tools environment cannot use the project's .venv")

    return venv


def prepare_environment(request: PreparationRequest, run: Runner = subprocess.run) -> Path:
    """Prepare an isolated virtual environment with only the locked tool packages."""
    if request.python_version != TOOL_PYTHON:
        raise LockedToolsError(f"Release tools require Python {TOOL_PYTHON}, not {request.python_version}")

    _validated_venv(request.venv)
    packages = resolve_environment(read_lock(request.lock_path), request.environment)
    requirements = write_requirements(packages, request.venv.with_name(f"{request.venv.name}.requirements.txt"))
    interpreter = request.venv / "bin" / "python"
    _run_tool_command(["uv", "venv", "--python", request.python_version, str(request.venv)], run)
    _run_tool_command(
        ["uv", "pip", "install", "--python", str(interpreter),
         "--require-hashes", "--no-deps", "--only-binary", ":all:", "-r", str(requirements)],
        run,
    )

    return interpreter


def main(argv: Sequence[str] | None = None, run: Runner = subprocess.run) -> int:
    """Prepare one release tools environment from the pinned lock file."""
    parser = argparse.ArgumentParser(
        prog="python tools/packaging/locked_tools.py",
        description="Prepare an isolated release tools environment from uv.lock.",
    )
    parser.add_argument("--environment", required=True, help="tool environment to prepare")
    parser.add_argument("--venv", required=True, help="folder for the isolated tools environment")
    parser.add_argument("--python", default=TOOL_PYTHON, help=f"tool interpreter version ({TOOL_PYTHON})")
    parser.add_argument("--lock", default=str(LOCK_FILE), help="path to the pinned uv.lock")
    arguments = parser.parse_args(argv)

    request = PreparationRequest(
        environment=arguments.environment,
        venv=Path(arguments.venv),
        lock_path=Path(arguments.lock),
        python_version=arguments.python,
    )
    try:
        python = prepare_environment(request, run=run)
    except LockedToolsError as error:
        print(f"::error::{error}", file=sys.stderr)
        return 1

    print(python)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
