from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest

from runtime.audio import CHUNK
from runtime.safety import StopFlag
from tests.voice.test_listener_error import FailingSource, ListenerService, TrackedSource, error_messages


@pytest.fixture(autouse=True)
def logs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_LOGS", str(tmp_path))


class Talks(TrackedSource):
    """A microphone that fails to be read as many times as it is told, and then has nothing to say."""

    def __init__(self, failures: int) -> None:
        super().__init__()
        self.failures = failures

    def __iter__(self) -> Iterator[np.ndarray]:
        if self.entered <= self.failures:
            raise ZeroDivisionError("float division by zero")
        yield np.zeros(CHUNK, dtype=np.float32)


def run(service: ListenerService) -> list[str]:
    try:
        service.start()
        service._thread.join(5)
        assert not service._thread.is_alive()
    finally:
        service.close()

    return [data["value"] for kind, data in service.events if kind == "state"]


@pytest.mark.parametrize(("failures", "starts", "told"), [(1, 2, 1), (5, 2, 2)], ids=["once", "always"])
def test_a_listener_that_fails_starts_again_once_before_it_says_that_it_stopped(
    failures: int, starts: int, told: int,
) -> None:
    service = ListenerService()
    service.stop_flag, service.source = StopFlag(), Talks(failures)

    states = run(service)

    assert service.source.entered == starts
    assert error_messages(service) == ["ZeroDivisionError"] * told
    assert states == ["idle", "idle", "stopped"]


def test_a_listener_that_was_stopped_does_not_start_again_after_a_failure() -> None:
    service = ListenerService()
    service.stop_flag = StopFlag()
    source = service.source = FailingSource(ZeroDivisionError(), on_iterate=lambda: service._stopped.set())

    run(service)

    assert source.entered == 1
