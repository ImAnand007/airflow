from __future__ import annotations

from runtime import preferences
from runtime.fast import READY
from runtime.recall import store
from runtime.recollection import handler
from tests.support.live_fakes import FakeSession, screen as screen
from tests.support.memory_commands import (
    NOTES,
    REMEMBER,
    build as build,
    clean_preferences as clean_preferences,
    recall_file as recall_file,
)


def test_partial_memory_speech_neither_fires_actions_nor_drafts(build) -> None:
    cloud = FakeSession()
    live, executor = build({REMEMBER: [(0, "open", READY, NOTES, "open notes")]})
    live.cloud = cloud

    live.update(REMEMBER, "en", quiet_ms=500)
    live.q.join()
    live._maybe_draft(REMEMBER, "en", 500)

    assert executor.ran == [] and cloud.calls == [] and live.fired == {}


def test_dry_run_guide_and_stop_never_mutate_memory(build, recall_file, tmp_path) -> None:
    dry, _ = build(dry_run=True)
    dry_report = dry.finish(REMEMBER, "en")
    assert store.load(recall_file) == []
    assert [entry["status"] for entry in dry_report.actions] == ["dry_run"]

    preferences.save(preferences.Preferences(mode="guide"), str(tmp_path / "settings.json"))
    guided, _ = build()
    guided_report = guided.finish(REMEMBER, "en")
    assert store.load(recall_file) == []
    assert guided_report.answer == handler.message("en", "refused")

    stopped, executor = build()
    executor.stop.set()
    stopped.finish(REMEMBER, "en")
    assert store.load(recall_file) == []


def test_a_memory_turn_does_not_keep_last_run_usage_or_recent_records(build, recall_file) -> None:
    live, _ = build()
    live.last_run = object()
    recent = []

    class RecordingRecent:
        def record(self, *args) -> None:
            recent.append(args)

    class RecordingMeasurement:
        def __init__(self) -> None:
            self.finished = False

        def finish(self, *args) -> None:
            self.finished = True

        def close(self) -> None:
            return None

    measurement = RecordingMeasurement()
    live.recent = RecordingRecent()
    live.measurement = measurement

    live.finish(REMEMBER, "en")

    assert live.last_run is None and recent == [] and not measurement.finished
