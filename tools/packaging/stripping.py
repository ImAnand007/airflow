from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

STRIP = "/usr/bin/strip"


def erase_builder(program: Path, builder_folders: Sequence[Path],
                  run: Callable[..., object] = subprocess.run) -> None:
    """Take out of a program the list of source and object files the linker keeps for a debugger.

    Args:
        program: The executable, before it is signed.
        builder_folders: Folders of the build machine that must not be named in it.
        run: Process launcher, replaced by a fake in tests.

    Raises:
        RuntimeError: When the program still names one of the folders.
    """
    run([STRIP, "-S", str(program)], check=True)

    contents = program.read_bytes()
    named = [folder for folder in builder_folders if str(folder).encode("utf-8") in contents]
    if named:
        raise RuntimeError(f"{program.name} still names a folder of this computer")


def main(argv: Sequence[str]) -> int:
    """Clean the program named first of the folders named after it."""
    program, *builder_folders = (Path(argument) for argument in argv)
    try:
        erase_builder(program, [folder.resolve() for folder in builder_folders])
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"the app could not be cleaned of its build folders: {error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
