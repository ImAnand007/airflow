from __future__ import annotations

import argparse
import json
import os
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from tools.packaging import build_dmg
from tools.packaging.payload import stage_payload, validate_payload
from tools.packaging.release import ROOT, release_version
from tools.packaging.version import VERSION_PATTERN, ReleaseValidationError

BUNDLED_PAYLOAD_KEY = "FreefallBundledPayload"
PAYLOAD_COMPONENTS = ("Contents", "Resources", "Payload")
SETTINGS_NAME = "dmg-settings.py"
BACKGROUND_NAME = "background.png"
SIZES_NAME = "sizes.json"
STAGED_FILE_MODE = 0o644
TEMP_PREFIX = "freefall-offline-"
STAGING_PREFIX = ".freefall-offline-"
PayloadValidator = Callable[[Path, str], None]
PayloadStager = Callable[[Path, Path, str], dict[str, int] | None]
Runner = Callable[..., subprocess.CompletedProcess[str]]
BackgroundDrawer = Callable[[str], str]
Linker = Callable[[Path, Path], None]
BUILD_ERRORS = (OSError, ValueError, RuntimeError, subprocess.SubprocessError)


@dataclass(frozen=True)
class OfflineRequest:
    payload: Path
    release: str
    out: Path


@dataclass(frozen=True)
class OfflineDependencies:
    run: Runner = field(default_factory=lambda: subprocess.run)
    validate: PayloadValidator = field(default_factory=lambda: validate_payload)
    stage: PayloadStager = field(default_factory=lambda: stage_payload)
    app_bundle: Path = field(default_factory=lambda: Path(build_dmg.APP_BUNDLE))
    draw_background: BackgroundDrawer = field(default_factory=lambda: build_dmg.draw_background)
    link: Linker = field(default_factory=lambda: os.link)


def validate_release(release: str) -> None:
    """Refuse a release string that is not a safe version name.

    Args:
        release: Release version used in the disk image name and bundle metadata.

    Raises:
        ReleaseValidationError: The release is not a supported version string.
    """
    if VERSION_PATTERN.fullmatch(release) is None:
        raise ReleaseValidationError(f"Unsupported release version: {release!r}")


def offline_dmg_name(release: str) -> str:
    """The disk image file name for an offline build."""
    return f"Freefall-{release}-offline.dmg"


def retarget_app_command(command: Sequence[str], app: str) -> list[str]:
    """Point a build_dmg app command at the private copy of the bundle.

    Args:
        command: Command produced by build_dmg for the production bundle.
        app: Path of the private app bundle copy.

    Returns:
        The command with its last argument replaced by the private bundle path.

    Raises:
        ValueError: The command does not target the production app bundle.
    """
    if not command or command[-1] != build_dmg.APP_BUNDLE:
        raise ValueError("expected a command that targets the built app bundle")

    return [*command[:-1], app]


def command_plan(app: Path, settings: Path, dmg: Path) -> list[list[str]]:
    """List the commands of an offline build without running any of them."""
    target = build_dmg.DmgTarget(str(settings), str(dmg))
    commands = [
        build_dmg.app_build_command(),
        retarget_app_command(build_dmg.local_signing_command(), str(app)),
        retarget_app_command(build_dmg.verifying_command(), str(app)),
    ]
    commands.extend(build_dmg.image_commands(target, None, None, str(settings.parent)))

    return commands


def write_offline_info_plist(plist_path: Path, release: str) -> None:
    """Write the app plist for a bundled payload with no remote setup address."""
    build_dmg.write_info_plist(str(plist_path), release, "")
    with plist_path.open("rb") as file:
        info = plistlib.load(file)

    info.pop(build_dmg.SETUP_URL_KEY, None)
    info[BUNDLED_PAYLOAD_KEY] = True
    info["CFBundleShortVersionString"] = release

    with plist_path.open("wb") as file:
        plistlib.dump(info, file)


def run_command(command: Sequence[str], runner: Runner) -> None:
    """Run one packaging command from the repository root."""
    runner(list(command), check=True, cwd=ROOT)


def prepare_app(request: OfflineRequest, dependencies: OfflineDependencies, work: Path) -> Path:
    """Copy the production bundle into a private folder and stage its payload."""
    app_copy = work / build_dmg.APP_NAME
    shutil.copytree(dependencies.app_bundle, app_copy, symlinks=True)
    payload_destination = app_copy.joinpath(*PAYLOAD_COMPONENTS)
    if payload_destination.exists() or payload_destination.is_symlink():
        raise FileExistsError(f"the payload destination already exists: {payload_destination}")

    payload_destination.parent.mkdir(parents=True, exist_ok=True)
    bytes_by_destination = dependencies.stage(request.payload, payload_destination, request.release)
    if bytes_by_destination is not None:
        write_payload_sizes(payload_destination, bytes_by_destination)
    write_offline_info_plist(app_copy / "Contents" / "Info.plist", request.release)

    return app_copy


def write_payload_sizes(payload_destination: Path, bytes_by_destination: dict[str, int]) -> None:
    """Write sizes.json exclusively beside a staged manifest without replacing it."""
    sizes_path = payload_destination / SIZES_NAME
    contents = json.dumps(bytes_by_destination, separators=(",", ":"), sort_keys=True)
    try:
        with open(sizes_path, "x", encoding="utf-8") as file:
            file.write(contents)
        os.chmod(sizes_path, STAGED_FILE_MODE)
    except FileExistsError as error:
        raise FileExistsError(f"refusing to overwrite {sizes_path}") from error


def sign_and_verify(app_copy: Path, runner: Runner) -> None:
    """Ad hoc sign the private bundle and verify its strict signature."""
    signing = retarget_app_command(build_dmg.local_signing_command(), str(app_copy))
    verification = retarget_app_command(build_dmg.verifying_command(), str(app_copy))
    run_command(signing, runner)
    run_command(verification, runner)


def publish_image(staged: Path, target: Path, link: Linker = os.link) -> None:
    """Link the staged disk image into place without overwriting an existing one."""
    if not staged.is_file():
        raise FileNotFoundError(f"the disk image was not created: {staged}")

    try:
        link(staged, target)
    except FileExistsError as error:
        raise FileExistsError(f"refusing to overwrite {target}") from error
    finally:
        staged.unlink(missing_ok=True)


def build_image(request: OfflineRequest, dependencies: OfflineDependencies, work: Path) -> Path:
    """Draw the background, assemble the disk image and publish it atomically."""
    app_copy = work / build_dmg.APP_NAME
    background = Path(dependencies.draw_background(str(work / BACKGROUND_NAME)))
    settings = work / SETTINGS_NAME
    build_dmg.write_dmg_settings(str(settings), str(app_copy), str(background))

    target = request.out / offline_dmg_name(request.release)
    request.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=STAGING_PREFIX, dir=request.out) as staged_folder:
        staged = Path(staged_folder) / target.name
        image_target = build_dmg.DmgTarget(str(settings), str(staged))
        for command in build_dmg.image_commands(image_target, None, None, str(work)):
            run_command(command, dependencies.run)
        publish_image(staged, target, dependencies.link)

    return target


def build_offline(request: OfflineRequest, dependencies: OfflineDependencies) -> Path:
    """Build the offline disk image around a private signed copy of the app."""
    target = request.out / offline_dmg_name(request.release)
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"refusing to overwrite {target}")

    run_command(build_dmg.app_build_command(), dependencies.run)
    with tempfile.TemporaryDirectory(prefix=TEMP_PREFIX) as folder:
        work = Path(folder)
        app_copy = prepare_app(request, dependencies, work)
        sign_and_verify(app_copy, dependencies.run)
        return build_image(request, dependencies, work)


def run_dry_plan(request: OfflineRequest, dependencies: OfflineDependencies) -> int:
    """Validate the payload and print the offline commands without touching the disk."""
    try:
        dependencies.validate(request.payload, request.release)
    except BUILD_ERRORS as error:
        print(error, file=sys.stderr)
        return 1

    planned_folder = Path(tempfile.gettempdir()) / "freefall-offline"
    planned_app = planned_folder / build_dmg.APP_NAME
    settings = planned_folder / SETTINGS_NAME
    target = request.out / offline_dmg_name(request.release)
    for command in command_plan(planned_app, settings, target):
        print(shlex.join(command))

    return 0


def build_parser() -> argparse.ArgumentParser:
    """The command line parser of the offline disk image builder."""
    parser = argparse.ArgumentParser(prog="python tools/packaging/build_offline.py",
                                     description="Build a local-only disk image with a bundled payload.")
    parser.add_argument("--payload", required=True, help="folder with the offline payload to bundle")
    parser.add_argument("--release", default=release_version())
    parser.add_argument("--out", default=os.path.join(ROOT, "dist"))
    parser.add_argument("--dry-run", action="store_true", help="print every command and run none")

    return parser


def main(argv: Sequence[str] | None = None, *, dependencies: OfflineDependencies | None = None) -> int:
    """Build the offline disk image using an ad hoc signature and local payload."""
    arguments = build_parser().parse_args(argv)
    try:
        validate_release(arguments.release)
    except ReleaseValidationError as error:
        print(error, file=sys.stderr)
        return 1

    request = OfflineRequest(Path(arguments.payload).absolute(), arguments.release,
                             Path(arguments.out).absolute())
    tools = OfflineDependencies() if dependencies is None else dependencies
    if arguments.dry_run:
        return run_dry_plan(request, tools)

    try:
        target = build_offline(request, tools)
    except BUILD_ERRORS as error:
        print(error, file=sys.stderr)
        return 1

    print(f"dmg      {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
