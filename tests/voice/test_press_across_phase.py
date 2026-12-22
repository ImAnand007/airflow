from __future__ import annotations

from collections.abc import Iterator

from runtime.holdbuffer import HoldBuffer
from runtime.safety import StopFlag


class LongPhaseStop:
    def hear(self, chunk: object, is_key_open: bool | None) -> bool:
        return str(chunk).startswith("during")


def heard_after_command(*spoken: tuple[str, bool], is_hold: bool = True) -> list[object]:
    """What the listener hears next when each (chunk, key state) was read while a command ran."""
    keys: Iterator[bool] = iter([is_open for _, is_open in spoken])
    held = HoldBuffer([chunk for chunk, _ in spoken], is_hold, lambda: next(keys))
    stop = StopFlag()

    while held.read_during_command(LongPhaseStop(), stop):
        pass

    return [heard[1] for heard in held.heard_in_order()]


def test_a_sentence_that_outlives_the_task_is_heard_from_its_first_word() -> None:
    heard = heard_after_command(("during 1", True), ("during 2", True), ("after 1", True), ("after 2", False))

    assert heard == ["during 1", "during 2", "after 1", "after 2"]


def test_a_sentence_still_open_when_the_task_ends_is_kept_whole() -> None:
    assert heard_after_command(("during 1", False), ("during 2", True), ("during 3", True)) == ["during 2", "during 3"]


def test_a_sentence_finished_during_the_task_is_dropped_whole() -> None:
    heard = heard_after_command(("before 1", False), ("before 2", True), ("during 1", True), ("during 2", False),
                                ("after 1", False))

    assert heard == ["before 1", "after 1"]


def test_a_sentence_finished_before_the_long_phase_is_kept() -> None:
    heard = heard_after_command(("before 1", True), ("before 2", False), ("during 1", True), ("during 2", False))

    assert heard == ["before 1", "before 2"]


def test_without_a_key_what_was_heard_for_a_stop_is_not_kept() -> None:
    assert heard_after_command(("during 1", True), ("after 1", True), is_hold=False) == ["after 1"]
