from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable, Sequence

from tools.packaging.build_core import check_core
from tools.packaging.windows import layout
from tools.packaging.windows.errors import SUBPROCESS_ERRORS

PRODUCT_IMPORTS = (
    "runtime",
    "runtime.actions",
    "runtime.host",
    "runtime.host.windows.bridge",
    "numpy",
    "sounddevice",
    "soundfile",
    "safetensors",
    "huggingface_hub",
    "httpx",
    "yaml",
    "PIL",
    "tokenizers",
    "torch",
    "torchvision",
    "transformers",
    "websockets",
)
REQUIRED_FILES = (
    (layout.PYTHON_FOLDER, layout.INTERPRETER_NAME),
    (layout.PYTHON_FOLDER, layout.NATIVE_LIBRARY_NAME),
    (layout.CORE_FOLDER, layout.VERSION_FILE),
    (layout.CORE_FOLDER, "runtime", "server.py"),
    (layout.RELEASE_FILES[0],),
    (layout.RELEASE_FILES[1],),
)
IMPORT_SCRIPT = ("import importlib, sys\n"
                 "for name in sys.argv[1:]:\n"
                 "    try:\n"
                 "        importlib.import_module(name)\n"
                 "    except Exception as error:\n"
                 "        print(f'{name}: {type(error).__name__}: {error}')\n")
HANDSHAKE_SCRIPT = ("from runtime.host.windows.bridge import Bridge\n"
                    "print(Bridge().call('system.version', {}))\n")
HANDSHAKE_VERSION = "1"
IMPORTS_FAILED = "the staged interpreter could not import the product's modules"
HANDSHAKE_FAILED = "the handshake check could not run the staged interpreter"
STARTUP_FAILED = "the core check could not run the staged interpreter"


def missing_files(payload: str) -> list[str]:
    """The required payload files that are absent, by relative name."""
    return [os.path.join(*parts) for parts in REQUIRED_FILES
            if not os.path.isfile(os.path.join(payload, *parts))]


def has_site_packages(payload: str) -> bool:
    """Whether the staged interpreter holds at least one installed package."""
    folder = layout.site_packages(payload)
    return os.path.isdir(folder) and bool(os.listdir(folder))


def check_imports(core: str, python: str,
                  run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> list[str]:
    """The product's modules that do not import in the staged interpreter.

    Args:
        core: The staged `core` folder, put on the interpreter's path.
        python: The staged interpreter.
        run: Process launcher, replaced by a fake in tests.

    Returns:
        One line per module that failed to import.
    """
    try:
        completed = run([python, "-B", "-c", IMPORT_SCRIPT, *PRODUCT_IMPORTS],
                        capture_output=True, text=True, timeout=600, cwd=core)
    except SUBPROCESS_ERRORS:
        return [IMPORTS_FAILED]

    failures = [line for line in completed.stdout.splitlines() if line.strip()]

    if completed.returncode != 0:
        failures.append("the import check did not finish")

    return failures


def check_handshake(core: str, python: str,
                    run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> tuple[bool, str]:
    """Whether the native library answers the ABI handshake with version 1.

    Args:
        core: The staged `core` folder, put on the interpreter's path.
        python: The staged interpreter.
        run: Process launcher, replaced by a fake in tests.

    Returns:
        Whether the handshake answered 1, and the interpreter's answer.
    """
    try:
        completed = run([python, "-B", "-c", HANDSHAKE_SCRIPT],
                        capture_output=True, text=True, timeout=600, cwd=core)
    except SUBPROCESS_ERRORS:
        return False, HANDSHAKE_FAILED

    if completed.returncode != 0:
        return False, "the handshake check did not finish"

    answer = completed.stdout.strip()
    return answer == HANDSHAKE_VERSION, answer[-2000:]


def check_startup(core: str, python: str,
                  run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> list[str]:
    """Whether the staged core answers `ready` to the startup hello."""
    try:
        ok, _ = check_core(python, core, run=run)
    except SUBPROCESS_ERRORS:
        return [STARTUP_FAILED]

    if not ok:
        return ["the core does not answer ready to hello"]

    return []


def verify_payload(payload: str,
                   run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> list[str]:
    """Every problem that keeps the staged payload from running, empty when it is sound.

    The checks import, start and hand-shake only: they never drive the desktop, open a window or
    call a paid API, so they are safe to run unattended.
    """
    problems = [f"the payload is missing {name}" for name in missing_files(payload)]

    if not has_site_packages(payload):
        problems.append("the payload has no installed packages in python/Lib/site-packages")

    if problems:
        return problems

    python = os.path.join(payload, layout.PYTHON_FOLDER, layout.INTERPRETER_NAME)
    core = layout.core_folder(payload)

    problems.extend(check_startup(core, python, run=run))
    problems.extend(check_imports(core, python, run=run))

    ok, output = check_handshake(core, python, run=run)
    if not ok:
        problems.append(f"the native handshake did not answer {HANDSHAKE_VERSION}: {output}")

    return problems


def main(argv: Sequence[str] | None = None,
         run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.packaging.windows.verify",
                                     description="Verify a staged Windows payload.")
    parser.add_argument("--payload", required=True, help="the staged payload folder")
    arguments = parser.parse_args(argv)

    payload = os.path.abspath(arguments.payload)
    problems = verify_payload(payload, run=run)

    if problems:
        print("the payload did not verify:", file=sys.stderr)
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1

    print(f"verified {payload}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
