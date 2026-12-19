import json
import queue
import threading
import time

from runtime import wire

_END = object()


class Pipe:
    """The client's standard input: lines the test feeds, one at a time, until it ends."""

    def __init__(self):
        self._queue: queue.Queue = queue.Queue()

    def __iter__(self):
        return self

    def __next__(self) -> str:
        item = self._queue.get()
        if item is _END:
            raise StopIteration
        return item

    def feed(self, record: dict) -> None:
        self._queue.put(json.dumps(record))

    def feed_raw(self, text: str) -> None:
        self._queue.put(text)

    def end(self) -> None:
        self._queue.put(_END)


class Recording:
    """The core's standard output: the records it wrote, waitable from the test's thread."""

    def __init__(self):
        self._condition = threading.Condition()
        self._buffer = ""

    def write(self, text: str) -> int:
        with self._condition:
            self._buffer += text
            self._condition.notify_all()
        return len(text)

    def flush(self) -> None:
        pass

    def records(self) -> list:
        return [wire.decode(line) for line in self._lines()]

    def wait_for(self, predicate, timeout: float = 3.0):
        deadline = time.monotonic() + timeout
        with self._condition:
            while True:
                found = next((record for record in (wire.decode(line) for line in self._lines())
                              if predicate(record)), None)
                if found is not None:
                    return found
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AssertionError(f"no matching record; got {self._buffer!r}")
                self._condition.wait(remaining)

    def _lines(self) -> list:
        with self._condition:
            raw = self._buffer
        return [line for line in raw.split("\n") if line]
