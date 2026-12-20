from __future__ import annotations

from collections.abc import Callable

import pytest

from runtime import host
from runtime.guards import install, require_healthy
from runtime.safety import StopFlag
from runtime.service import Service
from runtime.stop import GuardSet, GuardStop


class FakeWatcher:
    def __init__(self, is_healthy: bool = True) -> None:
        self.is_healthy = is_healthy
        self.start_calls = 0

    def start(self) -> bool:
        self.start_calls += 1
        return self.is_healthy


class FakeGuards:
    def __init__(self, escape_starts: bool = True, takeover_starts: bool = True) -> None:
        self.escape = FakeWatcher(escape_starts)
        self.takeover = FakeWatcher(takeover_starts)
        self.stop_flags: list[StopFlag] = []
        self.takeover_calls = 0
        self.escape_on_stop: Callable[[], None] | None = None

    def escape_watcher(self, stop: StopFlag, window_s: float = 0.45,
                       on_stop: Callable[[], None] | None = None) -> FakeWatcher:
        self.stop_flags.append(stop)
        self.escape_on_stop = on_stop
        return self.escape

    def takeover_watcher(self, stop: StopFlag, on_takeover: Callable[[str], None] | None = None) -> FakeWatcher:
        self.takeover_calls += 1
        self.stop_flags.append(stop)
        return self.takeover

    def hold_key(self, name: str, on_down: Callable[[], None] | None = None,
                 on_up: Callable[[], None] | None = None) -> object:
        return object()

    def secure_input_active(self) -> bool:
        return True


class FakeHost:
    def __init__(self, guards: FakeGuards) -> None:
        self.guards = guards


def test_install_starts_both_guards_against_one_stop_flag() -> None:
    guards = FakeGuards()

    result = install(guards)

    assert isinstance(result.stop, GuardStop)
    assert result.escape is guards.escape
    assert result.takeover is guards.takeover
    assert result.warnings == []
    assert result.is_healthy
    assert guards.stop_flags == [result.stop, result.stop]
    assert guards.escape.start_calls == 1
    assert guards.takeover.start_calls == 1


def test_install_gives_the_stop_key_the_on_stop_callback() -> None:
    guards = FakeGuards()
    hushed: list[bool] = []

    install(guards, on_stop=lambda: hushed.append(True))

    assert guards.escape_on_stop is not None
    guards.escape_on_stop()
    assert hushed == [True]


def test_the_service_registers_its_hush_with_the_stop_key() -> None:
    guards = FakeGuards()
    host.set_host(FakeHost(guards))
    try:
        service = Service()
        service._new_guards()
    finally:
        host.set_host(None)

    assert guards.escape_on_stop == service._hush_at_stop


def test_install_uses_the_current_host_guards_when_no_adapter_is_given() -> None:
    guards = FakeGuards()
    host.set_host(FakeHost(guards))
    try:
        result = install()
    finally:
        host.set_host(None)

    assert result.escape is guards.escape
    assert result.takeover is guards.takeover
    assert result.is_healthy


def test_install_fails_closed_when_the_stop_key_watcher_cannot_start() -> None:
    guards = FakeGuards(escape_starts=False)

    result = install(guards)

    assert result.escape is guards.escape
    assert result.takeover is None
    assert result.warnings == ["the double-Escape stop key could not be installed"]
    assert not result.is_healthy
    assert guards.takeover_calls == 0
    with pytest.raises(PermissionError, match="double-Escape"):
        require_healthy(result)


def test_install_fails_closed_when_the_takeover_watcher_cannot_start() -> None:
    guards = FakeGuards(takeover_starts=False)

    result = install(guards)

    assert result.escape is guards.escape
    assert result.takeover is None
    assert result.warnings == ["the stop-on-user-input watcher could not be installed"]
    assert not result.is_healthy
    with pytest.raises(PermissionError, match="stop-on-user-input"):
        require_healthy(result)


def test_require_healthy_returns_a_healthy_guard_set() -> None:
    guards = install(FakeGuards())

    assert require_healthy(guards) is guards


def test_require_healthy_refuses_missing_guards() -> None:
    with pytest.raises(PermissionError, match="a guard is missing or lost its event tap"):
        require_healthy(None)


def test_require_healthy_refuses_a_missing_takeover_guard() -> None:
    guards = GuardSet(GuardStop(), FakeWatcher(), None)

    with pytest.raises(PermissionError, match="a guard is missing or lost its event tap"):
        require_healthy(guards)


@pytest.mark.parametrize("escape_is_healthy, takeover_is_healthy", [(False, True), (True, False)])
def test_require_healthy_refuses_a_lost_guard(escape_is_healthy: bool, takeover_is_healthy: bool) -> None:
    warning = "the tap stopped responding"
    guards = GuardSet(GuardStop(), FakeWatcher(escape_is_healthy), FakeWatcher(takeover_is_healthy), [warning])

    with pytest.raises(PermissionError, match=warning):
        require_healthy(guards)


def test_require_healthy_reports_every_warning() -> None:
    guards = GuardSet(GuardStop(), FakeWatcher(False), None, ["the stop key was lost", "the takeover tap was lost"])

    with pytest.raises(PermissionError, match="the stop key was lost; the takeover tap was lost"):
        require_healthy(guards)
