from __future__ import annotations

from runtime.providers.process import ProcessResult


class FakeProcess:
    def __init__(self, lines=(), returncode=0, stderr="", timeout=False):
        self._lines = list(lines)
        self._returncode = returncode
        self._stderr = stderr
        self._timeout = timeout
        self.sent: list[str] = []
        self.stopped = False
        self.killed = False
        self.exhausted = False

    def lines(self):
        if self._timeout:
            raise TimeoutError("the fake program did not answer")
        for line in self._lines:
            yield line
        self.exhausted = True

    def send(self, text: str) -> None:
        self.sent.append(text)

    def result(self) -> ProcessResult:
        return ProcessResult(self._returncode, self._stderr)

    def stop(self) -> None:
        self.stopped = True

    def kill(self) -> None:
        self.killed = True


class FakeRunner:
    def __init__(self, process: FakeProcess):
        self.process = process
        self.calls: list[tuple] = []

    def __call__(self, argv, cwd, timeout_in_seconds):
        self.calls.append((list(argv), cwd, timeout_in_seconds))
        return self.process


class FakeTimer:
    def __init__(self, interval, function):
        self.interval = interval
        self.function = function
        self.daemon = False
        self.cancelled = False
        self.started = False

    def start(self) -> None:
        self.started = True

    def cancel(self) -> None:
        self.cancelled = True

    def fire(self) -> None:
        self.function()


class StubProvider:
    name = "stub"

    def __init__(self, name: str, is_usable: bool = True):
        self.name = name
        self._is_usable = is_usable

    def usable(self) -> bool:
        return self._is_usable

    def brain(self):
        raise AssertionError("the stub provider's brain is never built")

    def warm(self) -> None:
        return None


def installed_only(*names):
    def which(name):
        return f"/opt/bin/{name}" if name in names else None
    return which
