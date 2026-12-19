from __future__ import annotations

import sys
from collections.abc import Callable

import pytest

from .stress import SWITCH_INTERVALS


def child_main(
    argv: list[str],
    *,
    test: Callable[[list[str]], int] = pytest.main,
    set_interval: Callable[[float], None] = sys.setswitchinterval,
) -> int:
    """Run selected tests with an allowed switch interval."""
    has_selected_file = any(argument.endswith(".py") for argument in argv[1:] if not argument.startswith("-"))
    if len(argv) < 2 or not has_selected_file:
        print("error: interval and selected test files are required", file=sys.stderr)
        return 2

    try:
        interval = float(argv[0])
    except ValueError:
        print("error: interval must be a configured switch interval", file=sys.stderr)
        return 2

    if interval not in SWITCH_INTERVALS:
        print("error: interval must be a configured switch interval", file=sys.stderr)
        return 2

    set_interval(interval)

    return int(test(argv[1:]))


if __name__ == "__main__":
    raise SystemExit(child_main(sys.argv[1:]))
