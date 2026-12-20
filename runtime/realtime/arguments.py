from __future__ import annotations


def lines_of(value: object) -> list[str]:
    """Read nonempty action lines from a tool argument."""
    if isinstance(value, str):
        return [line for line in value.splitlines() if line.strip()]
    if isinstance(value, (list, tuple)):
        return [str(line) for line in value if str(line).strip()]
    return []
