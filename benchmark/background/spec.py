from __future__ import annotations

from dataclasses import dataclass

# The YAML keyword for "whichever browser the run opens pages in": the system default browser
# differs between Macs, so a browser task cannot name its bundle id.
BROWSER_TARGET = "browser"
KNOWN_KEYS = frozenset({"target", "needs_front", "close_target_after_seconds"})


@dataclass(frozen=True)
class BackgroundSpec:
    target: str
    needs_front: bool = False
    close_target_after_seconds: float | None = None


def parse_background(raw: object, task_id: str) -> BackgroundSpec | None:
    """Read a task's `background` mapping, refusing what the runner cannot use.

    Args:
        raw: The mapping as the YAML file has it, or None for an ordinary task.
        task_id: The task it belongs to, named in every error.

    Returns:
        The declaration, or None when the task is not a background task.

    Raises:
        ValueError: The mapping is malformed.
    """
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError(f"task {task_id!r}: background must be a mapping")

    unknown = sorted(set(raw) - KNOWN_KEYS)
    if unknown:
        raise ValueError(f"task {task_id!r}: unknown background key(s) {', '.join(unknown)}")

    return BackgroundSpec(target=_valid_target(raw.get("target"), task_id),
                          needs_front=_valid_flag(raw.get("needs_front", False), task_id),
                          close_target_after_seconds=_valid_delay(raw.get("close_target_after_seconds"), task_id))


def is_declared_target(spec: BackgroundSpec, bundle_id: str, browsers: set[str]) -> bool:
    """Whether the app the stage left in front is the one the task declares as its target."""
    if spec.target == BROWSER_TARGET:
        return bundle_id.lower() in {browser.lower() for browser in browsers}
    return bundle_id.lower() == spec.target.lower()


def _valid_target(target: object, task_id: str) -> str:
    if not isinstance(target, str) or not (target == BROWSER_TARGET or "." in target):
        raise ValueError(f"task {task_id!r}: background target must be a bundle id or {BROWSER_TARGET!r}")
    return target


def _valid_flag(flag: object, task_id: str) -> bool:
    if not isinstance(flag, bool):
        raise ValueError(f"task {task_id!r}: background needs_front must be true or false")
    return flag


def _valid_delay(delay: object, task_id: str) -> float | None:
    if delay is None:
        return None
    if isinstance(delay, bool) or not isinstance(delay, (int, float)) or delay <= 0:
        raise ValueError(f"task {task_id!r}: close_target_after_seconds must be a positive number")
    return float(delay)
