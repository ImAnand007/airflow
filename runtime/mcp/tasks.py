from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass, replace

from .enums import TaskStatus

MAX_TASKS = 100


@dataclass(frozen=True)
class TaskRecord:
    identifier: str
    text: str
    status: str
    result: str = ""


class TaskTable:
    def __init__(self, limit: int = MAX_TASKS) -> None:
        self._lock = threading.Lock()
        self._tasks: OrderedDict[str, TaskRecord] = OrderedDict()
        self._limit = limit
        self._counter = 0

    def create(self, text: str) -> TaskRecord:
        """Add a running task and return it, dropping the oldest past the limit."""
        with self._lock:
            self._counter += 1
            identifier = f"task-{self._counter}"
            record = TaskRecord(identifier=identifier, text=text, status=TaskStatus.RUNNING)
            self._tasks[identifier] = record
            while len(self._tasks) > self._limit:
                self._tasks.popitem(last=False)

            return record

    def finish(self, identifier: str, status: str, result: str) -> None:
        """Record the outcome of a task; an unknown identifier is ignored."""
        with self._lock:
            record = self._tasks.get(identifier)
            if record is None:
                return

            self._tasks[identifier] = replace(record, status=status, result=result)

    def get(self, identifier: str) -> TaskRecord | None:
        """The task with this identifier, or None."""
        with self._lock:
            return self._tasks.get(identifier)

    def all(self) -> list[TaskRecord]:
        """Every task kept, oldest first."""
        with self._lock:
            return list(self._tasks.values())
