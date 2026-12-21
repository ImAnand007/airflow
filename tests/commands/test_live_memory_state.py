from __future__ import annotations

from runtime.fast import READY
from tests.support.live_fakes import screen as screen
from tests.support.memory_commands import (
    NOTES,
    REMEMBER,
    build as build,
    clean_preferences as clean_preferences,
    recall_file as recall_file,
)


class RecordingMeasurement:
    def __init__(self) -> None:
        self.finishes = 0
        self.cancels: list[tuple] = []

    def begin(self) -> None:
        return None

    def finish(self, *args) -> None:
        self.finishes += 1

    def cancel(self, *args) -> None:
        self.cancels.append(args)

    def close(self) -> None:
        return None


def test_changed_speech_from_memory_partial_to_ordinary_final_still_measures_usage(build) -> None:
    live, executor = build({"open notes": [(0, "open", READY, NOTES, "open notes")]})
    live.start()
    measurement = RecordingMeasurement()
    live.measurement = measurement

    live.update(REMEMBER, "en", quiet_ms=500)
    live.finish("open notes", "en")

    assert executor.ran == [NOTES]
    assert measurement.finishes == 1 and measurement.cancels == []
    assert live._memory_turn is False and live._memory_speech is False


def test_a_finished_memory_turn_clears_flags_for_the_next_ordinary_request(build) -> None:
    live, executor = build({"open notes": [(0, "open", READY, NOTES, "open notes")]})
    live.start()
    measurement = RecordingMeasurement()
    live.measurement = measurement

    memory_report = live.finish(REMEMBER, "en")
    assert memory_report.private is True and measurement.finishes == 0
    assert live._memory_turn is False and live._memory_speech is False

    live.finish("open notes", "en")
    assert executor.ran == [NOTES]
    assert measurement.finishes == 1


def test_a_cancelled_memory_request_clears_flags_for_the_next_ordinary_request(build) -> None:
    live, executor = build({"open notes": [(0, "open", READY, NOTES, "open notes")]})
    live.start()
    measurement = RecordingMeasurement()
    live.measurement = measurement

    live.update(REMEMBER, "en", quiet_ms=500)
    live.cancel()
    assert measurement.cancels == []
    assert live._memory_turn is False and live._memory_speech is False

    live.finish("open notes", "en")
    assert executor.ran == [NOTES]
    assert measurement.finishes == 1


def test_ordinary_speech_after_a_memory_partial_can_be_cancelled_as_usage(build) -> None:
    live, _ = build()
    live.start()
    measurement = RecordingMeasurement()
    live.measurement = measurement

    live.update(REMEMBER, "en", quiet_ms=500)
    live.update("open notes", "en")
    live.cancel()

    assert len(measurement.cancels) == 1
    assert live._memory_turn is False and live._memory_speech is False
