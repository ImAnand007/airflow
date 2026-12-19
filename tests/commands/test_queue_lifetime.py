from __future__ import annotations

import threading
import weakref

from runtime.command_queue import Command, CommandQueue


class RawInput(str):
    pass


class ObservingQueue(CommandQueue):
    def __init__(self) -> None:
        super().__init__()
        self.waiting = threading.Event()
        self._take_calls = 0

    def take(self) -> Command | None:
        """Signal when the worker starts waiting for its second command."""
        self._take_calls += 1
        if self._take_calls == 2:
            self.waiting.set()

        return super().take()


def test_worker_releases_the_raw_input_while_waiting_for_the_next_command() -> None:
    queue = ObservingQueue()
    finished = threading.Event()
    raw = RawInput("una contraseña")
    reference = weakref.ref(raw)

    def execute(text: str, lang: str, generation: int) -> None:
        finished.set()

    worker = threading.Thread(target=queue.work, args=(execute, lambda error: None), daemon=True)
    worker.start()
    queue.put(raw, "es")
    del raw

    assert finished.wait(2.0)
    assert queue.waiting.wait(2.0)
    assert reference() is None

    queue.close()
    worker.join(2.0)

    assert not worker.is_alive()


def test_worker_releases_the_raw_input_while_waiting_after_a_failed_command() -> None:
    queue = ObservingQueue()
    reported = threading.Event()
    errors: list[Exception] = []
    raw = RawInput("contraseña")
    reference = weakref.ref(raw)

    def execute(text: str, lang: str, generation: int) -> None:
        raise ValueError("failed")

    def report(error: Exception) -> None:
        errors.append(error)
        reported.set()

    worker = threading.Thread(target=queue.work, args=(execute, report), daemon=True)
    worker.start()
    queue.put(raw, "es")
    del raw

    assert reported.wait(2.0)
    assert queue.waiting.wait(2.0)
    assert reference() is None

    queue.close()
    worker.join(2.0)

    assert not worker.is_alive()
    assert len(errors) == 1


def test_a_cancelled_failed_command_releases_the_raw_input_without_reporting() -> None:
    queue = ObservingQueue()
    entered = threading.Event()
    release = threading.Event()
    reported = threading.Event()
    raw = RawInput("secreto")
    reference = weakref.ref(raw)

    def execute(text: str, lang: str, generation: int) -> None:
        entered.set()
        release.wait(2.0)
        raise ValueError("failed")

    def report(error: Exception) -> None:
        reported.set()

    worker = threading.Thread(target=queue.work, args=(execute, report), daemon=True)
    worker.start()
    queue.put(raw, "es")
    del raw

    assert entered.wait(2.0)

    queue.cancel()
    release.set()

    assert queue.waiting.wait(2.0)
    assert not reported.is_set()
    assert reference() is None

    queue.close()
    worker.join(2.0)

    assert not worker.is_alive()
