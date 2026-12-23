from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from packaging.utils import canonicalize_name

from tools.packaging import birthplace, macho, pruning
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
RUNTIME_PACKAGING_FILES = (
    "build_runtime.py",
    "pruning.py",
    "birthplace.py",
    "macho.py",
    "archives.py",
    "interpreter.py",
    "release.py",
    "runtime.entitlements",
)
PYTHON_VERSION_PATTERN = re.compile(r"\d+\.\d+\.\d+")
PRUNE_FLAG = "--prune"
EXPORT_FILTERS = ("--frozen", "--no-dev", "--no-emit-project")
EXPORT_OPTIONS = ("--no-header", "--no-annotate", "--format", "requirements-txt")
INSTALL_FLAGS = ("--require-hashes", "--no-deps", "--python-platform", INSTALL_PLATFORM)


def effective_excludes(without: Sequence[str]) -> tuple[str, ...]:
    """What the runtime leaves out: the named default, plus whatever `--without` adds."""
    return tuple(dict.fromkeys(RUNTIME_EXCLUDES + tuple(without)))


def _read_text(path: str) -> str:
    with open(path, encoding="utf-8") as file:
        return file.read()


def runtime_key(python_version: str, excluded: Sequence[str],
                read_text: Callable[[str], str] = _read_text,
                interpreter_fingerprint: str = "", uv_version: str = "") -> str:
    """Twelve hex characters that identify what an unsigned runtime build would hold.

    The lock file, the exact interpreter patch version and executable fingerprint, the uv
    version, the packages left out, every runtime packaging script and its entitlements, the
    imports the product needs and the installation recipe: a change to any of them is a
    different runtime.
    """
    ingredients = [
        read_text(os.path.join(ROOT, LOCK_FILE)),
        python_version,
        interpreter_fingerprint,
        uv_version,
        "\n".join(sorted(canonicalize_name(name) for name in excluded)),
        *(f"{name}\n{read_text(os.path.join(PACKAGING, name))}" for name in RUNTIME_PACKAGING_FILES),
        "\n".join(PRODUCT_IMPORTS),
        "\n".join(EXPORT_FILTERS + (PRUNE_FLAG,) + EXPORT_OPTIONS + INSTALL_FLAGS),
        f"MACOSX_DEPLOYMENT_TARGET={DEPLOYMENT_TARGET}",
        f"ARCH_PLATFORM={ARCH_PLATFORM}",
    ]
    return hashlib.sha256(KEY_SEPARATOR.join(ingredients).encode("utf-8")).hexdigest()[:KEY_LENGTH]


def resolve_python(version: str, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> str:
    """The install prefix of the standalone CPython `uv python` knows, symlinks resolved."""
    completed = run(["uv", "python", "find", version], capture_output=True, text=True)
    if completed.returncode != 0 or not completed.stdout.strip():
        raise RuntimeError(f"uv python find {version} found no interpreter: {completed.stderr.strip()}")
    executable = os.path.realpath(completed.stdout.strip().splitlines()[0])
    return os.path.dirname(os.path.dirname(executable))


def read_python_version(prefix: str,
                        run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> str:
    """The exact interpreter version, including its patch number, reported by the resolved CPython."""
    executable = python_executable(prefix)
    completed = run([executable, "-c", "import platform; print(platform.python_version())"],
                    capture_output=True, text=True)
    version = completed.stdout.strip().splitlines()[0] if completed.stdout.strip() else ""

    if completed.returncode != 0 or PYTHON_VERSION_PATTERN.fullmatch(version) is None:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError(f"{executable} did not report a Python patch version: {detail}")

    return version


def hash_interpreter_executable(prefix: str) -> str:
    """The SHA-256 of the standalone interpreter binary, independent of its path."""
    with open(python_executable(prefix), "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read_uv_version(run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> str:
    """The version of uv that builds the runtime, read through the injected runner."""
    completed = run(["uv", "--version"], capture_output=True, text=True)
    version = completed.stdout.strip().splitlines()[0] if completed.stdout.strip() else ""

    if completed.returncode != 0 or not version:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError(f"uv --version did not report its version: {detail}")

    return version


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

    completed = run(command, capture_output=True, text=True, cwd=ROOT)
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
    completed = run([python_executable(runtime), "-B", "-c", script, *modules], capture_output=True, text=True,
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


def main(argv: Sequence[str] | None = None,
         run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
         sign: Callable[[str, str | None], list[str]] = sign_runtime) -> int:
    parser = argparse.ArgumentParser(prog="python tools/packaging/build_runtime.py",
                                     description="Build the release runtime folder and its archive.")
    parser.add_argument("--out", help="folder for `runtime/` and its archive, outside the repository")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--key", action="store_true", help="print the build key and build nothing")
    modes.add_argument("--prepare", action="store_true", help="build the unsigned runtime folder and stop")
    modes.add_argument("--package", action="store_true",
                       help="sign the prepared runtime folder and write its archive")
    parser.add_argument("--python", default=DEFAULT_PYTHON, help="the standalone CPython uv should find")
    parser.add_argument("--without", action="append", default=[],
                        help="a package to leave out, with what only it needs")
    arguments = parser.parse_args(argv)

    excluded = effective_excludes(arguments.without)
    if not arguments.key and not arguments.out:
        print("a folder is needed: --out", file=sys.stderr)
        return 1

    try:
        prefix = resolve_python(arguments.python, run=run)
        python_version = read_python_version(prefix, run=run)
        interpreter_fingerprint = hash_interpreter_executable(prefix)
        uv_version = read_uv_version(run=run)
    except (OSError, RuntimeError) as error:
        print(f"the interpreter could not be resolved: {error}", file=sys.stderr)
        return 1

    key = runtime_key(python_version, excluded, interpreter_fingerprint=interpreter_fingerprint,
                      uv_version=uv_version)
    if arguments.key:
        print(key)
        return 0

    work = os.path.abspath(arguments.out)
    os.makedirs(work, exist_ok=True)
    runtime = os.path.join(work, "runtime")
    if not arguments.package:
        try:
            copy_python(prefix, runtime)
            install_packages(runtime, excluded, run=run)
            removed = pruning.prune_tree(runtime)
            birthplace.erase(runtime, (prefix, runtime))
        except (OSError, RuntimeError) as error:
            print(f"the runtime could not be built: {error}", file=sys.stderr)
            return 1

        print(f"key      {key}")
        print(f"pruned   {len(removed)} entries out of {runtime}")

        broken = check_imports(runtime, run=run)
        if broken:
            print("the built runtime cannot import what the product needs:", file=sys.stderr)
            print("\n".join(broken), file=sys.stderr)
            return 1
        print(f"imports  {len(PRODUCT_IMPORTS)} modules the product needs load from the built runtime")

    if arguments.prepare:
        return 0

    identity = os.environ.get("AIRFLOW_SIGN_IDENTITY")
    if arguments.package and not identity:
        print("--package needs AIRFLOW_SIGN_IDENTITY", file=sys.stderr)
        return 1
    if arguments.package and not os.path.isdir(runtime):
        print(f"no prepared runtime at {runtime}", file=sys.stderr)
        return 1

    try:
        signed = sign(runtime, identity)
    except macho.SigningError as error:
        print(f"signing failed: {error}", file=sys.stderr)
        return 1
    if identity:
        print(f"signed   {len(signed)} Mach-O files")
    else:
        print("unsigned AIRFLOW_SIGN_IDENTITY is not set: the Mach-O files are left as they are")

    archive = os.path.join(work, f"runtime-{key}-{ARCH_PLATFORM}.tar.xz")
    build_archive(runtime, archive)
    checksum, size = digest_and_size(archive)
    print(f"archive  {archive}")
    print(f"sha256   {checksum}")
    print(f"bytes    {size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
