from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from tools.packaging import entitlement_checks
from tools.packaging.integrity import (CHECKSUMS, CORE_GLOB, DMG_GLOB, MANIFEST, RUNTIME_PATTERN, ReleaseAssets,
                                       asset_problems, checksum_problems, item_problems, manifest_problems,
                                       named_assets, read_checksums, read_manifest)
from tools.packaging.release import release_version
from tools.packaging.runtime_archive import RuntimeBinary, extract_runtime_machos

APP_NAME = "Freefall.app"
CODESIGN = "/usr/bin/codesign"
NOTARYTOOL = "/usr/bin/xcrun"
HDIUTIL = "/usr/bin/hdiutil"
SPCTL = "/usr/sbin/spctl"
Runner = Callable[..., subprocess.CompletedProcess]


def release_problems(folder: str, release: str) -> list[str]:
    """Everything locally wrong with the exact assets of a release folder."""
    problems = asset_problems(folder, release)
    if problems:
        return problems

    assets = named_assets(folder, release)
    problems = manifest_problems(assets, release, read_manifest(folder))
    problems.extend(checksum_problems(assets))

    return problems


@dataclass(frozen=True)
class TrustedSigner:
    identity: str
    team: str


def signature_problems(assets: ReleaseAssets, identity: str, runner: Runner) -> list[str]:
    """Whether the image, its app and the runtime pass signature and Gatekeeper checks."""
    dmg = assets.dmg
    problems = command_problems(runner, [
        [CODESIGN, "--verify", "--strict", dmg],
        [NOTARYTOOL, "stapler", "validate", dmg],
        [SPCTL, "--assess", "--type", "open", "--context", "context:primary-signature", "-v", dmg],
        [HDIUTIL, "verify", dmg]])

    problems.extend(signer_problems(dmg, identity, runner))
    if problems:
        return problems

    mountpoint = tempfile.mkdtemp(prefix="freefall-dmg-")
    attached = False
    detached = False
    try:
        attach = [HDIUTIL, "attach", dmg, "-nobrowse", "-readonly", "-mountpoint", mountpoint]
        result = run_command(runner, attach)
        if result.returncode != 0:
            problems.append(failed_command(attach, result))
        else:
            attached = True
            app_problems, app_team = app_signature_check(mountpoint, identity, runner)
            problems.extend(app_problems)
            if app_team is not None:
                signer = TrustedSigner(identity, app_team)
                problems.extend(runtime_signature_problems(assets.runtime, signer, runner))
    finally:
        if attached:
            detach = [HDIUTIL, "detach", mountpoint]
            result = run_command(runner, detach)
            detached = result.returncode == 0
            if not detached:
                problems.append(failed_command(detach, result))
        if not attached or detached:
            os.rmdir(mountpoint)

    return problems


def app_signature_problems(mountpoint: str, identity: str, runner: Runner) -> list[str]:
    """Verify the mounted application's signature and identity."""
    problems, _team = app_signature_check(mountpoint, identity, runner)

    return problems


def app_signature_check(mountpoint: str, identity: str, runner: Runner) -> tuple[list[str], str | None]:
    """Verify the mounted app and return the signing team it was checked against."""
    app = os.path.join(mountpoint, APP_NAME)
    problems = command_problems(runner, [
        [CODESIGN, "--verify", "--deep", "--strict", "--verbose=2", app],
        [NOTARYTOOL, "stapler", "validate", app],
        [SPCTL, "-a", "-vvv", "-t", "exec", app]])
    description, description_problems = signer_description(app, runner)
    problems.extend(description_problems)
    if description_problems:
        return problems, None

    problems.extend(identity_problems(identity, description))
    if problems:
        return problems, None

    problems.extend(entitlement_checks.app_problems(app, description, runner))
    if problems:
        return problems, None

    return problems, signer_fields(description).get("TeamIdentifier")


def signer_problems(path: str, identity: str, runner: Runner) -> list[str]:
    """Match the leaf signing certificate and team on either artifact."""
    description, problems = signer_description(path, runner)
    if problems:
        return problems

    return identity_problems(identity, description)


def signer_description(path: str, runner: Runner) -> tuple[str, list[str]]:
    """What codesign says about one artifact's signer, or the failed command."""
    command = [CODESIGN, "-dvvv", path]
    described = run_command(runner, command)
    if described.returncode != 0:
        return "", [failed_command(command, described)]

    return described.stdout + described.stderr, []


def signer_fields(description: str) -> dict[str, str]:
    """The first value codesign printed for each detail field."""
    fields: dict[str, str] = {}
    for line in description.splitlines():
        name, _, value = line.partition("=")
        fields.setdefault(name, value.strip())

    return fields


def identity_problems(identity: str, description: str) -> list[str]:
    """Whether the app is signed by the expected Developer ID authority with its team."""
    fields = signer_fields(description)
    authority = fields.get("Authority")
    team = fields.get("TeamIdentifier")
    problems: list[str] = []
    if authority != identity:
        problems.append(f"the app is signed by {authority or 'no Developer ID authority'}, not {identity}")
    if not team or f"({team})" not in (authority or ""):
        problems.append("the app's team identifier does not match its authority")

    return problems


def runtime_signature_problems(archive: str, signer: TrustedSigner, runner: Runner) -> list[str]:
    """Verify every Mach-O binary in the runtime archive with the app's Developer ID team."""
    with tempfile.TemporaryDirectory(prefix="freefall-runtime-") as folder:
        binaries, problems = extract_runtime_machos(archive, folder)
        if problems:
            return problems

        problems.extend(entitlement_checks.missing_interpreter_problems(binaries))
        for binary in binaries:
            problems.extend(runtime_binary_problems(binary, signer, runner))

        return problems


def runtime_binary_problems(binary: RuntimeBinary, signer: TrustedSigner, runner: Runner) -> list[str]:
    """Whether one extracted runtime Mach-O verifies and matches the app's signer."""
    command = [CODESIGN, "--verify", "--strict", "--verbose=2", binary.path]
    result = run_command(runner, command)
    problems: list[str] = []
    if result.returncode != 0:
        problems.append(f"runtime binary {binary.name} failed signature verification: "
                        f"{failed_command(command, result)}")

    description, description_problems = signer_description(binary.path, runner)
    if description_problems:
        problems.extend(f"runtime binary {binary.name} could not be read: {problem}"
                        for problem in description_problems)
        return problems

    problems.extend(f"runtime binary {binary.name} {problem}"
                    for problem in runtime_identity_problems(signer, description))
    problems.extend(entitlement_checks.runtime_problems(binary, description, runner))

    return problems


def runtime_identity_problems(signer: TrustedSigner, description: str) -> list[str]:
    """Whether a runtime binary carries the app's Developer ID authority and team."""
    fields = signer_fields(description)
    authority = fields.get("Authority")
    team = fields.get("TeamIdentifier")
    problems: list[str] = []
    if authority != signer.identity:
        problems.append(f"is signed by {authority or 'no Developer ID authority'}, not {signer.identity}")
    if not team or f"({team})" not in (authority or ""):
        problems.append("team identifier does not match its authority")
    if team != signer.team:
        problems.append(f"is signed for team {team or 'none'}, not the app's team {signer.team}")

    return problems


def run_command(runner: Runner, command: Sequence[str]) -> subprocess.CompletedProcess:
    """Run one command through the injected runner and keep its output for the report."""
    return runner(list(command), capture_output=True, text=True)


def command_problems(runner: Runner, commands: Sequence[Sequence[str]]) -> list[str]:
    """Every command the runner refused, named with what it said."""
    problems: list[str] = []
    for command in commands:
        result = run_command(runner, command)
        if result.returncode != 0:
            problems.append(failed_command(command, result))

    return problems


def failed_command(command: Sequence[str], result: subprocess.CompletedProcess) -> str:
    """One refused command and the reason the tool gave."""
    detail = (result.stderr or result.stdout or "").strip()

    return f"{shlex.join(command)} failed: {detail}"


def report(problems: Sequence[str]) -> int:
    """Print every problem as an annotation and return the failure code."""
    for problem in problems:
        print(f"::error::{problem}", file=sys.stderr)

    return 1


def parse_arguments(argv: Sequence[str] | None = None,
                    release_reader: Callable[[], str] | None = None) -> argparse.Namespace:
    """Parse arguments, reading the project release only when it is not supplied."""
    parser = argparse.ArgumentParser(prog="python tools/packaging/verification.py",
                                     description="Verify the signed, notarized release assets before publishing.")
    parser.add_argument("--folder", default="dist")
    parser.add_argument("--release", default=None)
    parser.add_argument("--require-signed", action="store_true",
                        help="fail when the assets are not signed and notarized")
    arguments = parser.parse_args(argv)

    if arguments.release is None:
        read_release = release_version if release_reader is None else release_reader
        arguments.release = read_release()

    return arguments


def main(argv: Sequence[str] | None = None, runner: Runner = subprocess.run,
         environment: Mapping[str, str] = os.environ) -> int:
    """Verify the exact assets of a release before anything is published, through an injected runner."""
    arguments = parse_arguments(argv)

    folder = os.path.abspath(arguments.folder)
    problems = release_problems(folder, arguments.release)
    if problems:
        return report(problems)

    identity = environment.get("FREEFALL_SIGN_IDENTITY") or None
    if identity is None:
        if arguments.require_signed:
            return report(["the release is not signed: FREEFALL_SIGN_IDENTITY is not set"])
        print("verification  the local assets match; no signing identity, so the Apple checks were skipped")
        return 0

    problems = signature_problems(named_assets(folder, arguments.release), identity, runner)
    if problems:
        return report(problems)

    print("verification  the release is signed, notarized and accepted by Gatekeeper")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
