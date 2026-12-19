from __future__ import annotations

import pytest

from runtime import host
from runtime.live import LiveCommand
from runtime.safety import StopFlag


class FakeApps:
    def __init__(self):
        self.launched: list[str] = []

    def launch(self, path: str) -> bool:
        self.launched.append(path)
        return True


class FakeHost:
    def __init__(self):
        self.apps = FakeApps()


class FakeExecutor:
    def __init__(self, front: bool = False, dry_run: bool = False):
        self.last_opened = "/Applications/Notes.app"
        self.front = front
        self.stop = StopFlag()
        self.dry_run = dry_run
        self.waits: list[tuple[str, float]] = []

    def wait_front(self, path: str, timeout: float = 4.0) -> bool:
        self.waits.append((path, timeout))
        return self.front


class StoppingExecutor(FakeExecutor):
    def wait_front(self, path: str, timeout: float = 4.0) -> bool:
        self.waits.append((path, timeout))
        self.stop.set()
        return False


@pytest.fixture(autouse=True)
def fake_host():
    fake = FakeHost()
    host.set_host(fake)
    yield fake
    host.set_host(None)


def make_command(executor: FakeExecutor, line: str = 'open_app "Notes"') -> LiveCommand:
    command = object.__new__(LiveCommand)
    command.fired = {0: line}
    command.ex = executor
    command.halted = ""
    command.refused = False
    return command


def test_retry_launches_through_the_host_when_the_app_stayed_behind(fake_host):
    executor = FakeExecutor(front=False)

    make_command(executor)._ensure_front()

    assert fake_host.apps.launched == ["/Applications/Notes.app"]
    assert executor.waits == [("/Applications/Notes.app", 1.5)]


def test_retry_does_not_launch_when_the_app_is_already_in_front(fake_host):
    executor = FakeExecutor(front=True)

    make_command(executor)._ensure_front()

    assert fake_host.apps.launched == []


def test_retry_does_not_launch_when_the_user_stopped_it(fake_host):
    executor = StoppingExecutor(front=False)

    make_command(executor)._ensure_front()

    assert fake_host.apps.launched == []


def test_retry_does_not_launch_after_another_action(fake_host):
    executor = FakeExecutor(front=False)

    make_command(executor, line="key cmd+n")._ensure_front()

    assert fake_host.apps.launched == []
    assert executor.waits == []


def test_retry_does_not_launch_in_a_dry_run(fake_host):
    executor = FakeExecutor(front=False, dry_run=True)

    make_command(executor)._ensure_front()

    assert fake_host.apps.launched == []
    assert executor.waits == []


def test_retry_does_not_launch_after_a_halted_command(fake_host):
    executor = FakeExecutor(front=False)
    command = make_command(executor)
    command.halted = "the app that was opened did not come to the front"

    command._ensure_front()

    assert fake_host.apps.launched == []
    assert executor.waits == []
