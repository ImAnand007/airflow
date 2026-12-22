import json
import queue
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from runtime.actions import Action
from runtime.mcp.enums import Mode, TaskStatus
from runtime.mcp.facade import ActionResult, Observation
from runtime.mcp.tasks import TaskRecord, TaskTable

_END = object()


class Streams:
    def __init__(self) -> None:
        self._lines: queue.Queue = queue.Queue()
        self._condition = threading.Condition()
        self._buffer = ""

    def __iter__(self) -> Iterator[str]:
        return self

    def __next__(self) -> str:
        item = self._lines.get()
        if item is _END:
            raise StopIteration
        return item

    def feed(self, payload: dict | str) -> None:
        self._lines.put(json.dumps(payload) if isinstance(payload, dict) else payload)

    def end(self) -> None:
        self._lines.put(_END)

    def write(self, text: str) -> int:
        with self._condition:
            self._buffer += text
            self._condition.notify_all()

        return len(text)

    def flush(self) -> None:
        pass

    def messages(self) -> list[dict]:
        return [json.loads(line) for line in self._buffer.split("\n") if line]

    def wait_for(self, predicate: Callable[[dict], bool], timeout: float = 3.0) -> dict:
        deadline = time.monotonic() + timeout
        with self._condition:
            while True:
                found = next((message for message in self.messages() if predicate(message)), None)
                if found is not None:
                    return found
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AssertionError(f"no matching message; got {self._buffer!r}")
                self._condition.wait(remaining)


class FakeFacade:
    def __init__(self) -> None:
        self.observed: list[bool] = []
        self.tasks_started: list[tuple[str, str]] = []
        self.actions: list[tuple[str, str]] = []
        self.questions: list[tuple[str, str]] = []
        self.stopped = 0
        self.resumed: list[int] = []
        self.mode = Mode.DRY_RUN
        self.table = TaskTable()
        self.block_tasks = False
        self.running = threading.Event()
        self.release = threading.Event()

    def observe(self, include_picture: bool) -> Observation:
        self.observed.append(include_picture)
        picture = b"\xff\xd8\xff" if include_picture else None
        return Observation(text='app "Fake"\n#1 button "Go"', picture=picture)

    def run_task(self, text: str, language: str, arrival: int | None = None) -> str:
        record = self.table.create(text)
        self.tasks_started.append((text, language))
        if self.block_tasks:
            self.running.set()
            self.release.wait(3.0)
            self.table.finish(record.identifier, TaskStatus.STOPPED, "stopped")
        else:
            self.table.finish(record.identifier, TaskStatus.DONE, f"did {text}")
        return record.identifier

    def task_status(self, identifier: str) -> TaskRecord | None:
        return self.table.get(identifier)

    def tasks(self) -> list[TaskRecord]:
        return self.table.all()

    def act(self, action: Action, language: str) -> ActionResult:
        self.actions.append((action.line(), language))
        return ActionResult(line=action.line(), status="done")

    def judge(self, question: str, language: str, arrival: int | None = None) -> str:
        self.questions.append((question, language))
        return "yes"

    def stop(self) -> None:
        self.stopped += 1
        self.release.set()

    def arrive(self) -> int:
        return self.stopped

    def resume(self, arrival: int) -> None:
        self.resumed.append(arrival)

    def set_mode(self, mode: str) -> None:
        self.mode = Mode(mode)

    @contextmanager
    def serialize(self) -> Iterator[None]:
        """Stand in for the service lock without serializing tests that do not ask for it."""
        yield
