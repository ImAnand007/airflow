from __future__ import annotations

import threading
from typing import Protocol

import pytest

from runtime import keys
from runtime.actions import Action, parse_line
from runtime.axtree import Snapshot
from runtime.executor import DRY, Executor
from runtime.host import events
from runtime.result import Result

HARDWARE_BUNDLE_ID = "com.apple.ScreenContinuity"
ORDINARY_BUNDLE_ID = "com.example.simulated"
BARRIER_TIMEOUT_SECONDS = 2.0
THREAD_JOIN_TIMEOUT_SECONDS = 5.0


class KeyboardGuard(Protocol):
    def take_attempts(self) -> list[str]: ...


class ModeInspectingExecutor(Executor):
    def __init__(self) -> None:
        super().__init__(reader=object(), dry_run=True)
        self.observed_modes: list[bool] = []
        self.nested_modes: list[bool] = []
        self.nested_snapshot: Snapshot | None = None
        self.should_fail = False

    def _run(self, action: Action, snapshot: Snapshot | None, lang_code: str) -> Result:
        self.observed_modes.append(keys.is_hardware_app())
        if self.should_fail:
            raise RuntimeError("input mode probe")

        if self.nested_snapshot is not None:
            nested = ModeInspectingExecutor()
            nested.run(action, self.nested_snapshot, lang_code)
            self.nested_modes.extend(nested.observed_modes)
            self.observed_modes.append(keys.is_hardware_app())

        return Result(DRY, action.line())


def _snapshot_for(bundle_id: str) -> Snapshot:
    return Snapshot(app={"name": "Probe", "bundle_id": bundle_id, "pid": 1}, elements=[])


def _assert_no_input_side_effects(keyboard_guard: KeyboardGuard) -> None:
    assert keyboard_guard.take_attempts() == []
    assert events.owns_any() is False


def _observe_mode_in_thread(
    bundle_id: str,
    barrier: threading.Barrier,
    observations: dict[str, bool],
    errors: list[Exception],
) -> None:
    try:
        keys.acting_on(bundle_id)
        barrier.wait(timeout=BARRIER_TIMEOUT_SECONDS)
        observations[bundle_id] = keys.is_hardware_app()
    except Exception as error:
        errors.append(error)


def test_two_threads_keep_independent_input_modes(keyboard_guard: KeyboardGuard) -> None:
    barrier = threading.Barrier(2)
    observations: dict[str, bool] = {}
    errors: list[Exception] = []
    hardware_thread = threading.Thread(
        target=_observe_mode_in_thread,
        args=(HARDWARE_BUNDLE_ID, barrier, observations, errors),
    )
    ordinary_thread = threading.Thread(
        target=_observe_mode_in_thread,
        args=(ORDINARY_BUNDLE_ID, barrier, observations, errors),
    )

    try:
        hardware_thread.start()
        ordinary_thread.start()
        hardware_thread.join(timeout=THREAD_JOIN_TIMEOUT_SECONDS)
        ordinary_thread.join(timeout=THREAD_JOIN_TIMEOUT_SECONDS)
    finally:
        keys.acting_on(None)

    assert not hardware_thread.is_alive()
    assert not ordinary_thread.is_alive()
    assert errors == []
    assert observations == {HARDWARE_BUNDLE_ID: True, ORDINARY_BUNDLE_ID: False}
    _assert_no_input_side_effects(keyboard_guard)


def test_executor_restores_previous_mode_after_a_normal_run(keyboard_guard: KeyboardGuard) -> None:
    executor = ModeInspectingExecutor()

    try:
        keys.acting_on(HARDWARE_BUNDLE_ID)
        result = executor.run(parse_line("wait"), _snapshot_for(ORDINARY_BUNDLE_ID), "en")

        assert result.status == DRY
        assert executor.observed_modes == [False]
        assert keys.is_hardware_app() is True
    finally:
        keys.acting_on(None)

    _assert_no_input_side_effects(keyboard_guard)


def test_executor_restores_previous_mode_after_an_exception(keyboard_guard: KeyboardGuard) -> None:
    executor = ModeInspectingExecutor()
    executor.should_fail = True

    try:
        keys.acting_on(HARDWARE_BUNDLE_ID)
        with pytest.raises(RuntimeError, match="input mode probe"):
            executor.run(parse_line("wait"), _snapshot_for(ORDINARY_BUNDLE_ID), "en")

        assert executor.observed_modes == [False]
        assert keys.is_hardware_app() is True
    finally:
        keys.acting_on(None)

    _assert_no_input_side_effects(keyboard_guard)


def test_executor_restores_outer_mode_after_nested_execution(keyboard_guard: KeyboardGuard) -> None:
    executor = ModeInspectingExecutor()
    executor.nested_snapshot = _snapshot_for(ORDINARY_BUNDLE_ID)

    try:
        keys.acting_on(None)
        result = executor.run(parse_line("wait"), _snapshot_for(HARDWARE_BUNDLE_ID), "en")

        assert result.status == DRY
        assert executor.nested_modes == [False]
        assert executor.observed_modes == [True, True]
        assert keys.is_hardware_app() is False
    finally:
        keys.acting_on(None)

    _assert_no_input_side_effects(keyboard_guard)
