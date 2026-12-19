from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from packaging.utils import canonicalize_name

from tools.packaging import macho, pruning
from tools.packaging.archives import build_archive, digest_and_size
from tools.packaging.interpreter import python_executable
from tools.packaging.release import PACKAGING, ROOT, RUNTIME_EXCLUDES

PRODUCT_IMPORTS = ("mlx_lm", "parakeet_mlx", "mlx_whisper", "mlx_audio", "tokenizers", "numpy", "sounddevice",
                   "soundfile", "httpx", "yaml", "PIL", "objc", "Quartz", "AppKit", "ApplicationServices", "Vision")
ARCH_PLATFORM = "macos-arm64"
INSTALL_PLATFORM = "aarch64-apple-darwin"
DEPLOYMENT_TARGET = "14.0"
DEFAULT_PYTHON = "3.12"
KEY_LENGTH = 12
KEY_SEPARATOR = "\x00"
LOCK_FILE = "uv.lock"
REQUIREMENTS_FILE = "requirements.txt"
PRUNE_FLAG = "--prune"
EXPORT_FILTERS = ("--frozen", "--no-dev", "--no-emit-project")
EXPORT_OPTIONS = ("--no-header", "--no-annotate", "--format", "requirements-txt")
INSTALL_FLAGS = ("--require-hashes", "--no-deps", "--python-platform", INSTALL_PLATFORM)


def effective_excludes(without: Sequence[str]) -> tuple[str, ...]:
    """What the runtime leaves out: the named default, plus whatever `--without` adds."""
    return tuple(dict.fromkeys(RUNTIME_EXCLUDES + tuple(without)))


def runtime_key(python_version: str, excluded: Sequence[str]) -> str:
    """Twelve hex characters that identify what a runtime build would hold.

    The lock file, the interpreter version, the packages left out, the prune rules, the
    imports the product needs and the installation recipe: a change to any of them is a
    different runtime.
    """
    ingredients = [
        _text(os.path.join(ROOT, LOCK_FILE)),
        python_version,
        "\n".join(sorted(canonicalize_name(name) for name in excluded)),
        _text(os.path.join(PACKAGING, "pruning.py")),
        "\n".join(PRODUCT_IMPORTS),
        "\n".join(EXPORT_FILTERS + (PRUNE_FLAG,) + EXPORT_OPTIONS + INSTALL_FLAGS),
        f"MACOSX_DEPLOYMENT_TARGET={DEPLOYMENT_TARGET}",
    ]
    return hashlib.sha256(KEY_SEPARATOR.join(ingredients).encode("utf-8")).hexdigest()[:KEY_LENGTH]


def _text(path: str) -> str:
    with open(path, encoding="utf-8") as file:
        return file.read()


def resolve_python(version: str, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> str:
    """The install prefix of the standalone CPython `uv python` knows, symlinks resolved."""
    completed = run(["uv", "python", "find", version], capture_output=True, text=True)
    if completed.returncode != 0 or not completed.stdout.strip():
        raise RuntimeError(f"uv python find {version} found no interpreter: {completed.stderr.strip()}")
    executable = os.path.realpath(completed.stdout.strip().splitlines()[0])
    return os.path.dirname(os.path.dirname(executable))


def copy_python(source: str, runtime: str) -> None:
    """Copy the interpreter whole. The symlink a venv would use cannot travel in an archive."""
    if os.path.isdir(runtime):
        shutil.rmtree(runtime)
    shutil.copytree(source, runtime, symlinks=True)


def export_requirements(excluded: Sequence[str] = (),
                        run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> str:
    """The hashed production requirements with every excluded package pruned.

    Args:
        excluded: Package names to leave out of the export.
        run: Process launcher, replaced by a fake in tests.

    Returns:
        The requirements text from `uv export`, ready for a hash-checked install.
    """
    command = ["uv", "export", *EXPORT_FILTERS]
    for name in excluded:
        command += [PRUNE_FLAG, canonicalize_name(name)]
    command += list(EXPORT_OPTIONS)

    completed = run(command, capture_output=True, text=True)
    if completed.returncode != 0:
        raise RuntimeError(f"the requirements could not be exported:\n{completed.stderr[-1200:]}")
    return completed.stdout


def install_packages(runtime: str, excluded: Sequence[str] = (),
                     run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> None:
    """Install the locked production requirements into the copied interpreter.

    Args:
        runtime: Folder holding the copied CPython.
        excluded: Package names to leave out of the export.
        run: Process launcher, replaced by a fake in tests.
    """
    folder = os.path.dirname(runtime)
    request = os.path.join(folder, REQUIREMENTS_FILE)
    requirements = export_requirements(excluded, run=run)
    with open(request, "w", encoding="utf-8") as file:
        file.write(requirements)

    command = ["uv", "pip", "install", "--python", python_executable(runtime), "--system",
               "--break-system-packages", *INSTALL_FLAGS, "-r", request]
    environment = {**os.environ, "MACOSX_DEPLOYMENT_TARGET": DEPLOYMENT_TARGET}
    completed = run(command, capture_output=True, text=True, env=environment)
    if completed.returncode != 0:
        raise RuntimeError(f"the packages could not be installed:\n{completed.stderr[-1200:]}")


def check_imports(runtime: str, modules: Sequence[str] = PRODUCT_IMPORTS,
                  run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> list[str]:
    """The product's own imports that fail in the built runtime, each with its error.

    The core answers `ready` before it has loaded a model, so a file pruned from a package only a
    model needs would otherwise be found by the first user.
    """
    script = ("import importlib, sys\n"
              "for name in sys.argv[1:]:\n"
              "    try:\n"
              "        importlib.import_module(name)\n"
              "    except Exception as error:\n"
              "        print(f'{name}: {type(error).__name__}: {error}')\n")
    completed = run([python_executable(runtime), "-c", script, *modules], capture_output=True, text=True,
                    timeout=600, cwd=runtime)
    failures = [line for line in completed.stdout.splitlines() if line.strip()]
    if completed.returncode != 0:
        failures.append(completed.stderr.strip()[-600:])
    return failures


def sign_runtime(runtime: str, identity: str | None) -> list[str]:
    """Sign every Mach-O file with the identity, or leave them as they are when none is set."""
    if not identity:
        return []
    signature = macho.Signature(identity, os.path.join(PACKAGING, "runtime.entitlements"))
    return macho.sign_tree(runtime, signature)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python tools/packaging/build_runtime.py",
                                     description="Build the release runtime folder and its archive.")
    parser.add_argument("--out", help="folder for `runtime/` and its archive, outside the repository")
    parser.add_argument("--key", action="store_true", help="print the build key and build nothing")
    parser.add_argument("--python", default=DEFAULT_PYTHON, help="the standalone CPython uv should find")
    parser.add_argument("--without", action="append", default=[], help="a package to leave out, with what only it needs")
    arguments = parser.parse_args(argv)

    excluded = effective_excludes(arguments.without)
    key = runtime_key(arguments.python, excluded)
    if arguments.key:
        print(key)
        return 0

    if not arguments.out:
        print("a folder is needed: --out", file=sys.stderr)
        return 1

    work = os.path.abspath(arguments.out)
    os.makedirs(work, exist_ok=True)
    runtime = os.path.join(work, "runtime")
    try:
        copy_python(resolve_python(arguments.python), runtime)
        install_packages(runtime, excluded)
    except (OSError, RuntimeError) as error:
        print(f"the runtime could not be built: {error}", file=sys.stderr)
        return 1

    removed = pruning.prune_tree(runtime)
    print(f"key      {key}")
    print(f"pruned   {len(removed)} entries out of {runtime}")

    broken = check_imports(runtime)
    if broken:
        print("the built runtime cannot import what the product needs:", file=sys.stderr)
        print("\n".join(broken), file=sys.stderr)
        return 1
    print(f"imports  {len(PRODUCT_IMPORTS)} modules the product needs load from the built runtime")

    identity = os.environ.get("FREEFALL_SIGN_IDENTITY")
    try:
        signed = sign_runtime(runtime, identity)
    except macho.SigningError as error:
        print(f"signing failed: {error}", file=sys.stderr)
        return 1
    if identity:
        print(f"signed   {len(signed)} Mach-O files with {identity}")
    else:
        print("unsigned FREEFALL_SIGN_IDENTITY is not set: the Mach-O files are left as they are")

    archive = os.path.join(work, f"runtime-{key}-{ARCH_PLATFORM}.tar.xz")
    build_archive(runtime, archive)
    checksum, size = digest_and_size(archive)
    print(f"archive  {archive}")
    print(f"sha256   {checksum}")
    print(f"bytes    {size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
