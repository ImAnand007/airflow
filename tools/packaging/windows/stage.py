from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass

if not __package__:
    _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    sys.path.insert(0, _root)

from tools.packaging.release import ROOT, release_version
from tools.packaging.windows import core, dependencies, layout, prefix, verify
from tools.packaging.windows.errors import SUBPROCESS_ERRORS

STAGING_ERRORS = (ValueError, RuntimeError, *SUBPROCESS_ERRORS)


@dataclass(frozen=True)
class StageRequest:
    python: str
    native: str
    out: str
    root: str
    release: str


def stage_payload(request: StageRequest,
                  run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> str:
    """Stage the Windows x64 payload into an empty `out` and return its path.

    Args:
        request: The interpreter, the native library, the output folder, the checkout and release.
        run: Process launcher, replaced by a fake in tests.

    Returns:
        The absolute path of the staged payload.

    Raises:
        ValueError: An input is rejected or the output folder is not absent or empty.
        RuntimeError: The dependencies could not be exported or installed.
    """
    interpreter = prefix.managed_prefix(request.python)
    layout.require_empty_output(request.out)

    os.makedirs(request.out, exist_ok=True)
    python_destination = layout.python_folder(request.out)
    prefix.copy_prefix(interpreter, python_destination)
    prefix.place_native(request.native, python_destination)

    dependencies.install_packages(request.root, layout.site_packages(request.out), run=run)

    core.stage_core(request.root, layout.core_folder(request.out), request.release)
    core.copy_release_files(request.root, request.out)
    return request.out


def main(argv: Sequence[str] | None = None,
         run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
         root: str = ROOT) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.packaging.windows.stage",
                                     description="Stage a self-contained Windows x64 payload.")
    parser.add_argument("--python", required=True, help="absolute uv-managed standalone python.exe")
    parser.add_argument("--native", required=True, help="absolute freefall_native.dll")
    parser.add_argument("--out", required=True, help="payload folder, absent or empty")
    parser.add_argument("--release", default=release_version())
    parser.add_argument("--verify", action="store_true", help="run the staged payload's checks")
    arguments = parser.parse_args(argv)

    request = StageRequest(os.path.abspath(arguments.python), os.path.abspath(arguments.native),
                           os.path.abspath(arguments.out), root, arguments.release)

    try:
        stage_payload(request, run=run)
    except STAGING_ERRORS as error:
        print(f"the payload could not be staged: {error}", file=sys.stderr)
        return 1

    print(f"payload  {request.out}")

    if not arguments.verify:
        return 0

    problems = verify.verify_payload(request.out, run=run)
    if problems:
        print("the staged payload did not verify:", file=sys.stderr)
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1

    print("verified the payload imports, starts and answers the native handshake")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
