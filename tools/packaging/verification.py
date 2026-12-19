from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from tools.packaging.integrity import (CHECKSUMS, CORE_GLOB, DMG_GLOB, MANIFEST, RUNTIME_PATTERN, ReleaseAssets,
                                       asset_problems, checksum_problems, item_problems, manifest_problems,
                                       named_assets, read_checksums, read_manifest)
from tools.packaging.release import release_version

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


def signature_problems(assets: ReleaseAssets, identity: str, runner: Runner) -> list[str]:
    """Whether the image and its app pass signature and Gatekeeper checks."""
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
            problems.extend(app_signature_problems(mountpoint, identity, runner))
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
    app = os.path.join(mountpoint, APP_NAME)
    problems = command_problems(runner, [
        [CODESIGN, "--verify", "--deep", "--strict", "--verbose=2", app],
        [NOTARYTOOL, "stapler", "validate", app],
        [SPCTL, "-a", "-vvv", "-t", "exec", app]])
    return problems + signer_problems(app, identity, runner)


def signer_problems(path: str, identity: str, runner: Runner) -> list[str]:
    """Match the leaf signing certificate and team on either artifact."""
    described = run_command(runner, [CODESIGN, "-dvvv", path])
    if described.returncode != 0:
        return [failed_command([CODESIGN, "-dvvv", path], described)]

    return identity_problems(identity, described.stdout + described.stderr)


def identity_problems(identity: str, description: str) -> list[str]:
    """Whether the app is signed by the expected Developer ID authority with its team."""
    fields: dict[str, str] = {}
    for line in description.splitlines():
        name, _, value = line.partition("=")
        fields.setdefault(name, value.strip())

    authority = fields.get("Authority")
    team = fields.get("TeamIdentifier")
    problems: list[str] = []
    if authority != identity:
        problems.append(f"the app is signed by {authority or 'no Developer ID authority'}, not {identity}")
    if not team or f"({team})" not in (authority or ""):
        problems.append("the app's team identifier does not match its authority")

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


def main(argv: Sequence[str] | None = None, runner: Runner = subprocess.run,
         environment: Mapping[str, str] = os.environ) -> int:
    """Verify the exact assets of a release before anything is published, through an injected runner."""
    parser = argparse.ArgumentParser(prog="python tools/packaging/verification.py",
                                     description="Verify the signed, notarized release assets before publishing.")
    parser.add_argument("--folder", default="dist")
    parser.add_argument("--release", default=release_version())
    parser.add_argument("--require-signed", action="store_true",
                        help="fail when the assets are not signed and notarized")
    arguments = parser.parse_args(argv)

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
