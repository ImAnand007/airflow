from __future__ import annotations

from enum import StrEnum


class Mode(StrEnum):
    ACT = "act"
    GUIDE = "guide"
    DRY_RUN = "dry-run"


class TaskStatus(StrEnum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    STOPPED = "stopped"
