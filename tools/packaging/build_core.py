from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from tools.packaging.archives import build_archive, digest_and_size
from tools.packaging.interpreter import python_executable
from tools.packaging.release import ROOT, release_version

CODE = ("runtime", "action", "transcription", "desktop", "vendor")
DATA_FOLDERS = ("lang", "prompts", "world")
DATA_FILE_SUFFIXES = (".yaml", ".json")
TRAINING_FILES = ("capture_apps.yaml", "capture_plan.yaml")
FOLDER_NAME = "core"
VERSION_FILE = "VERSION"
HELLO = '{"v":1,"type":"hello","client":"build_core","client_version":"0"}\n'


def copy_code(root: str, core: str) -> None:
    """The project's packages, each folder whole, at the root of the core."""
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    for name in CODE:
        shutil.copytree(os.path.join(root, name), os.path.join(core, name), ignore=ignore)


def copy_data(root: str, core: str) -> None:
    """The data the core reads at run time, by the allow-list: no recording, no screen, no eval set."""
    destination = os.path.join(core, "data")
    os.makedirs(destination)
    for entry in sorted(os.listdir(os.path.join(root, "data"))):
        source = os.path.join(root, "data", entry)
        if os.path.isdir(source) and entry in DATA_FOLDERS:
            shutil.copytree(source, os.path.join(destination, entry))
        elif os.path.isfile(source) and _is_read_at_run_time(entry):
            shutil.copy2(source, os.path.join(destination, entry))


def _is_read_at_run_time(name: str) -> bool:
    return name.endswith(DATA_FILE_SUFFIXES) and not name.startswith(".") and name not in TRAINING_FILES


def write_version(core: str, release: str) -> None:
    """`core/VERSION` carries the release string every other piece reads."""
    with open(os.path.join(core, VERSION_FILE), "w", encoding="utf-8") as file:
        file.write(release + "\n")


def check_core(python: str, core: str,
               run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> tuple[bool, str]:
    """Ask the built core for `ready`; the build fails when it does not answer."""
    completed = run([python, "-B", "-m", "runtime.server"], input=HELLO,
                    capture_output=True, text=True, timeout=600, cwd=core)
    if completed.returncode != 0:
        return False, completed.stderr.strip()[-2000:]
    return has_ready(completed.stdout), completed.stdout.strip()[-2000:]


def has_ready(records: str) -> bool:
    """Whether the core's answers carry a `ready` record."""
    for line in records.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict) and record.get("type") == "ready":
            return True
    return False


def build_core(root: str, core: str, release: str) -> None:
    """The core's packages, its data and its version, into an empty folder."""
    if os.path.isdir(core):
        shutil.rmtree(core)
    os.makedirs(core)
    copy_code(root, core)
    copy_data(root, core)
    write_version(core, release)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python tools/packaging/build_core.py",
                                     description="Build the release core folder and its archive.")
    parser.add_argument("--out", required=True, help="folder for `core/` and its archive, outside the repository")
    parser.add_argument("--release", default=release_version())
    parser.add_argument("--runtime", default=None, help="a built runtime folder to check the core with")
    arguments = parser.parse_args(argv)

    work = os.path.abspath(arguments.out)
    os.makedirs(work, exist_ok=True)
    core = os.path.join(work, FOLDER_NAME)
    try:
        build_core(ROOT, core, arguments.release)
    except (OSError, RuntimeError) as error:
        print(f"the core could not be built: {error}", file=sys.stderr)
        return 1

    if arguments.runtime:
        ok, output = check_core(python_executable(os.path.abspath(arguments.runtime)), core)
        if not ok:
            print("the built core does not answer ready to hello:", file=sys.stderr)
            print(output, file=sys.stderr)
            return 1
        print("ready    the core answers hello from the built runtime")

    archive = os.path.join(work, f"core-{arguments.release}.tar.xz")
    build_archive(core, archive)
    checksum, size = digest_and_size(archive)
    print(f"archive  {archive}")
    print(f"sha256   {checksum}")
    print(f"bytes    {size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
