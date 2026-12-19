from __future__ import annotations

import os
import platform
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HDIUTIL = "/usr/bin/hdiutil"
CODESIGN = "/usr/bin/codesign"
SWIFTC = "/usr/bin/swiftc"
APP_NAME = "Freefall.app"
HARNESS_SOURCE = Path("tools/checks/VerifyOfflineSetup.swift")
SETUP_SOURCE_DIRECTORY = Path("clients/macos/Sources/FreefallSetup")
SWIFT_TARGET = "arm64-apple-macos14.0"
MINIMUM_MACOS_VERSION = (14, 0)
WORKSPACE_PREFIX = "freefall-verify-offline-"
PLAN_WORKSPACE_NAME = "freefall-verify-offline"
WORKSPACE_MODE = 0o700
MOUNT_NAME, HOME_NAME, TEMPORARY_NAME = "mount", "home", "tmp"
MODULE_CACHE_NAME, BINARY_NAME = "module-cache", "verify"
COMMAND_TIMEOUT_IN_SECONDS = 900.0
HARNESS_ENVIRONMENT = {"FREEFALL_CLOUD": "0", "HF_HUB_OFFLINE": "1", "FREEFALL_MODELS_OFFLINE": "1"}
METRIC_NAMES = ("cold_pass_milliseconds", "second_pass_milliseconds", "total_bytes", "installed_bytes")
MAX_METRIC_DIGITS = 19
METRIC_LINE = re.compile(rf"^({'|'.join(METRIC_NAMES)})=([0-9]{{1,{MAX_METRIC_DIGITS}}})$", re.MULTILINE)
Runner = Callable[..., subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class Host:
    system: str
    machine: str
    macos_version: tuple[int, int]


@dataclass(frozen=True)
class Context:
    root: Path
    environment: Mapping[str, str]
    run: Runner
    host: Host
    timeout_in_seconds: float = COMMAND_TIMEOUT_IN_SECONDS
    workspace_parent: Path | None = None
    is_mounted: Callable[[Path], bool] = Path.is_mount


def parse_macos_version(version: str) -> tuple[int, int]:
    """Parse a dotted macOS version into major and minor numbers."""
    parts = [int(part) for part in version.split(".")[:2] if part.isdigit()]
    return (parts[0] if parts else 0, parts[1] if len(parts) > 1 else 0)


def default_context() -> Context:
    """Return the process context used by the command line entry point."""
    host = Host(platform.system(), platform.machine(), parse_macos_version(platform.mac_ver()[0]))
    return Context(ROOT, os.environ, subprocess.run, host)


def _validate_image(raw: str | None) -> tuple[Path | None, str | None]:
    if raw is None or not raw.strip():
        return None, "IMAGE is required: export IMAGE=/path/to/Freefall-offline.dmg"

    image = Path(raw).expanduser().absolute()
    try:
        info = os.lstat(image)
    except OSError:
        return None, f"IMAGE does not exist: {image}"
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        return None, f"unexpected path for IMAGE: {image}"
    if image.suffix.lower() != ".dmg" or info.st_size <= 0:
        return None, f"IMAGE must be a nonempty .dmg disk image: {image}"
    return image, None


def _path_problem(path: Path, root: Path, is_directory: bool) -> str | None:
    try:
        info = os.lstat(path)
    except OSError:
        return f"required checkout path is missing: {path}"
    expected = stat.S_ISDIR if is_directory else stat.S_ISREG
    if stat.S_ISLNK(info.st_mode) or not expected(info.st_mode):
        return f"unexpected path: {path}"
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return f"unexpected path outside the checkout: {path}"
    return None


def _harness_sources(root: Path) -> tuple[list[Path], str | None]:
    directory = root / SETUP_SOURCE_DIRECTORY
    harness = root / HARNESS_SOURCE
    problems = [_path_problem(directory, root, True), _path_problem(harness, root, False)]
    if problems[0] is not None or problems[1] is not None:
        return [], problems[0] or problems[1]

    sources = [entry for entry in sorted(directory.iterdir()) if entry.suffix == ".swift"]
    for entry in sources:
        problem = _path_problem(entry, root, False)
        if problem is not None:
            return [], problem
    if not sources:
        return [], f"no Swift setup sources found in {directory}"
    return [*sources, harness], None


def _create_workspace(context: Context) -> Path:
    root = Path(tempfile.mkdtemp(prefix=WORKSPACE_PREFIX, dir=context.workspace_parent))
    try:
        os.chmod(root, WORKSPACE_MODE)
        for name in (MOUNT_NAME, HOME_NAME, TEMPORARY_NAME, MODULE_CACHE_NAME):
            (root / name).mkdir(mode=WORKSPACE_MODE)
            os.chmod(root / name, WORKSPACE_MODE)
    except OSError:
        shutil.rmtree(root, ignore_errors=True)
        raise
    return root


def run_command(context: Context, command: Sequence[str],
                environment: Mapping[str, str] | None = None) -> tuple[str | None, str]:
    """Run one command without a shell and return any failure and standard output."""
    arguments = list(command)
    try:
        completed = context.run(arguments, shell=False, check=False, capture_output=True, text=True,
                                env=None if environment is None else dict(environment),
                                timeout=context.timeout_in_seconds)
    except subprocess.TimeoutExpired:
        return f"timed out after {context.timeout_in_seconds:g} seconds: {shlex.join(arguments)}", ""
    except OSError as error:
        return f"could not run {shlex.join(arguments)}: {error}", ""
    if completed.returncode != 0:
        detail = (completed.stderr or "").strip()
        suffix = f": {detail}" if detail else ""
        return f"{shlex.join(arguments)} failed with status {completed.returncode}{suffix}", ""
    return None, completed.stdout or ""


def verification_metrics(output: str) -> list[str]:
    """Return sanitized aggregate metric lines from harness output."""
    matches = METRIC_LINE.findall(output)
    readings = dict(matches)
    if len(matches) != len(readings) or len(readings) != len(METRIC_NAMES):
        return []
    return [f"{name}={readings[name]}" for name in METRIC_NAMES]


def _release(context: Context, workspace: Path, is_attached: bool) -> list[str]:
    mountpoint = workspace / MOUNT_NAME
    if is_attached or context.is_mounted(mountpoint):
        problem, _ = run_command(context, [HDIUTIL, "detach", str(mountpoint)])
        if problem is not None:
            return [problem, f"workspace kept because detach failed: {workspace}"]
    if context.is_mounted(mountpoint):
        return [f"workspace kept because {mountpoint} is still mounted"]
    try:
        shutil.rmtree(workspace)
    except OSError as error:
        return [f"could not remove workspace {workspace}: {error}"]
    return []


def _validated_mounted_app(mountpoint: Path) -> tuple[Path | None, str | None]:
    try:
        mount_info = os.lstat(mountpoint)
    except OSError:
        return None, f"temporary mountpoint is missing: {mountpoint}"
    app = mountpoint / APP_NAME
    try:
        app_info = os.lstat(app)
    except OSError:
        return None, f"unexpected path: {APP_NAME} is missing from the mounted image"
    if (stat.S_ISLNK(mount_info.st_mode) or not stat.S_ISDIR(mount_info.st_mode)
            or stat.S_ISLNK(app_info.st_mode) or not stat.S_ISDIR(app_info.st_mode)):
        return None, f"unexpected path: {app} must be a real directory"
    if app.resolve().parent != mountpoint.resolve():
        return None, f"unexpected path: {app} escapes the mountpoint"
    return app, None


def _compile_command(workspace: Path, sources: Sequence[Path]) -> list[str]:
    return [SWIFTC, "-swift-version", "6", "-parse-as-library", "-package-name", "Freefall",
            "-module-cache-path", str(workspace / MODULE_CACHE_NAME), "-target", SWIFT_TARGET,
            *[str(source) for source in sources], "-o", str(workspace / BINARY_NAME)]


def harness_environment(workspace: Path) -> dict[str, str]:
    """Return the offline environment restricted to the temporary workspace."""
    return {**HARNESS_ENVIRONMENT, "HOME": str(workspace / HOME_NAME),
            "TMPDIR": str(workspace / TEMPORARY_NAME)}


def _mounted_problems(context: Context, workspace: Path, sources: Sequence[Path]) -> tuple[list[str], list[str]]:
    app, problem = _validated_mounted_app(workspace / MOUNT_NAME)
    if app is None or problem is not None:
        return [problem or f"unexpected path: {APP_NAME} is missing"], []

    for command in ([CODESIGN, "--verify", "--strict", str(app)], _compile_command(workspace, sources)):
        problem, _ = run_command(context, command)
        if problem is not None:
            return [problem], []

    binary = workspace / BINARY_NAME
    try:
        info = os.lstat(binary)
    except OSError:
        return [f"the compiled verification tool was not created: {binary}"], []
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode) or binary.resolve().parent != workspace.resolve():
        return [f"unexpected path for the compiled verification tool: {binary}"], []

    command = [str(binary), str(app)]
    problem, output = run_command(context, command, harness_environment(workspace))
    return ([problem] if problem is not None else []), verification_metrics(output)


def _verify_image(context: Context, image: Path, sources: Sequence[Path]) -> tuple[list[str], list[str]]:
    try:
        workspace = _create_workspace(context)
    except OSError as error:
        return [f"could not create temporary workspace: {error}"], []
    problem, _ = run_command(context, [HDIUTIL, "verify", str(image)])
    mountpoint = workspace / MOUNT_NAME
    attach = [HDIUTIL, "attach", str(image), "-readonly", "-nobrowse", "-noautoopen",
              "-mountpoint", str(mountpoint)]
    if problem is None:
        problem, _ = run_command(context, attach)
    if problem is not None:
        return [problem, *_release(context, workspace, False)], []
    problems: list[str] = []
    metrics: list[str] = []
    try:
        problems, metrics = _mounted_problems(context, workspace, sources)
    finally:
        problems.extend(_release(context, workspace, True))
    return problems, metrics


def format_plan(image: Path, sources: Sequence[Path], workspace: Path) -> str:
    """Render the planned commands and offline environment without running them."""
    mountpoint = workspace / MOUNT_NAME
    app = mountpoint / APP_NAME
    commands = [[HDIUTIL, "verify", str(image)],
                [HDIUTIL, "attach", str(image), "-readonly", "-nobrowse", "-noautoopen",
                 "-mountpoint", str(mountpoint)],
                [CODESIGN, "--verify", "--strict", str(app)], _compile_command(workspace, sources),
                [str(workspace / BINARY_NAME), str(app)], [HDIUTIL, "detach", str(mountpoint)]]
    return "\n".join([*(shlex.join(command) for command in commands), "environment:",
                      *(f"  {name}={shlex.quote(value)}" for name, value in harness_environment(workspace).items())])


def report(problems: Sequence[str]) -> int:
    """Print every verification problem and return the failure status."""
    sys.stderr.write("".join(f"verify-offline-dmg: {problem}\n" for problem in problems))
    return 1


def main(argv: Sequence[str] | None = None, *, context: Context | None = None) -> int:
    """Run the offline disk image verification command line entry point."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments not in ([], ["--dry-run"]):
        raise SystemExit("usage: verify_offline_dmg.py [--dry-run]")
    is_dry_run = bool(arguments)
    active = default_context() if context is None else context
    image, image_problem = _validate_image(active.environment.get("IMAGE"))
    if image is None or image_problem is not None:
        return report([image_problem or "IMAGE is invalid"])

    problems = []
    if active.host.system != "Darwin" or active.host.machine != "arm64":
        problems.append("this check requires an Apple Silicon Mac running macOS")
    if active.host.macos_version < MINIMUM_MACOS_VERSION:
        problems.append("this check requires macOS 14 or later")
    sources, source_problem = _harness_sources(active.root)
    problems += [source_problem] if source_problem is not None else []
    if problems:
        return report(problems)

    if is_dry_run:
        parent = active.workspace_parent or Path(tempfile.gettempdir())
        print(format_plan(image, sources, parent / PLAN_WORKSPACE_NAME))
        return 0

    problems, metrics = _verify_image(active, image, sources)
    if problems:
        return report(problems)
    print(*metrics, f"verified offline image: {image}", sep="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
