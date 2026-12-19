from __future__ import annotations

import inspect

import pytest

from runtime.axtree import Snapshot
from runtime.executor import Executor

NOTES = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41}
MUSIC = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 51}


class FrontReader:
    def __init__(self, actual: object, pinned: object = None) -> None:
        self.actual = actual
        self.pinned = pinned
        self.actual_calls = 0

    def actual_front(self) -> object:
        self.actual_calls += 1
        if isinstance(self.actual, BaseException):
            raise self.actual
        return self.actual

    def front(self) -> object:
        if self.pinned is None:
            raise AssertionError("the pinned front must not be read")
        return self.pinned


class PinnedOnlyReader:
    def front(self) -> dict:
        return dict(NOTES)


def test_snapshot_bundle_id_takes_priority_over_the_actual_front() -> None:
    reader = FrontReader(actual=dict(MUSIC))
    executor = Executor(reader)
    snap = Snapshot(app=dict(NOTES))

    acted_on = executor._acted_on(snap)

    assert acted_on == "com.apple.Notes"
    assert reader.actual_calls == 0


def test_real_execution_without_a_snapshot_uses_the_actual_front_not_the_pinned_target() -> None:
    reader = FrontReader(actual=dict(MUSIC), pinned=dict(NOTES))
    executor = Executor(reader)

    assert executor._acted_on(None) == "com.apple.Music"


def test_dry_run_without_a_snapshot_does_not_look_up_the_front_app() -> None:
    reader = FrontReader(actual=RuntimeError("must not be read"))
    executor = Executor(reader, dry_run=True)

    assert executor._acted_on(None) is None
    assert reader.actual_calls == 0


def test_dry_run_still_reads_the_bundle_id_from_a_snapshot() -> None:
    reader = FrontReader(actual=dict(MUSIC))
    executor = Executor(reader, dry_run=True)

    assert executor._acted_on(Snapshot(app=dict(NOTES))) == "com.apple.Notes"
    assert reader.actual_calls == 0


def test_missing_actual_front_returns_none_without_reading_the_pinned_front() -> None:
    reader = PinnedOnlyReader()
    executor = Executor(reader)

    assert executor._acted_on(None) is None


def test_failing_actual_front_returns_none() -> None:
    reader = FrontReader(actual=RuntimeError("accessibility unavailable"))
    executor = Executor(reader)

    assert executor._acted_on(None) is None


@pytest.mark.parametrize("bundle_id", [None, "", 7, {"id": "com.apple.Notes"}])
def test_non_string_or_empty_bundle_ids_from_a_snapshot_return_none(bundle_id: object) -> None:
    reader = FrontReader(actual=dict(MUSIC))
    executor = Executor(reader)
    snap = Snapshot(app={"name": "Notes", "bundle_id": bundle_id})

    assert executor._acted_on(snap) is None
    assert reader.actual_calls == 0


@pytest.mark.parametrize("bundle_id", [None, "", 7, ["com.apple.Music"]])
def test_non_string_or_empty_bundle_ids_from_the_actual_front_return_none(bundle_id: object) -> None:
    reader = FrontReader(actual={"name": "Music", "bundle_id": bundle_id})
    executor = Executor(reader)

    assert executor._acted_on(None) is None


def test_acted_on_does_not_reference_platform_frameworks() -> None:
    source = inspect.getsource(Executor._acted_on)

    assert "AppKit" not in source
    assert "NSWorkspace" not in source
