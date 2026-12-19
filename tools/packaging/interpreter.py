from __future__ import annotations

import os

INTERPRETER_NAMES = ("python3", "python3.12", "python")


def python_executable(runtime: str) -> str:
    """The interpreter inside a built runtime folder."""
    for name in INTERPRETER_NAMES:
        candidate = os.path.join(runtime, "bin", name)
        if os.path.exists(candidate):
            return candidate
    raise RuntimeError(f"no interpreter under {runtime}/bin")
