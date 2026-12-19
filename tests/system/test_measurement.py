from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from pathlib import Path

import pytest

from action.mlx_selector import MLXSelector
from runtime.axtree import Snapshot
from runtime.fast import READY
from runtime.live import LiveCommand, LiveReport, listen
from runtime.measurement import Measurement
from runtime.measurement.local import PointerCall
from runtime.metrics import Event, Store
from runtime.planner import Call
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession
from tests.support.live_audio import Sentences, sentence


class MemoryRecorder:
    def __init__(self) -> None:
        self.events: list[Event] = []

    def record(self, event: Event) -> bool:
        """Retain an immutable observation without writing to disk."""
        self.events.append(event)
        return True


class EmptyReader:
    def front(self) -> None:
        """Represent an empty desktop."""
        return None


class AbstainingSelector(MLXSelector):
    def __init__(self) -> None:
        self.min_confidence = 0.7

    def decide(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str]) -> tuple[str, Call]:
        """Simulate an uncertain answer with a reused prefix."""
        call = Call(model="../private-path/models/selector", ms_total=30, ms_first_token=20,
                    prompt_tokens=9, completion_tokens=2, text="private answer")
        call.tokens_without_cache = 21
        call.confidence = 0.4
        return call.text, call


def command(store: MemoryRecorder) -> LiveCommand:
    """Use a simulated desktop and the production command lifecycle."""
    session = FakeSession()
    session.reader = EmptyReader()
    router = FakeRouter({"scroll down": [(0, "scroll", READY, "scroll down", "scroll down")]})
    live = LiveCommand(session, FakeExecutor(), router=router, log=lambda *_: None)
    live.measurement = Measurement(store)
    return live


def test_an_early_reply_and_a_rule_count_as_distinct_commands() -> None:
    store = MemoryRecorder()
    live = command(store)
    refreshes = []
    live.refresh_planner = lambda: refreshes.append(True)

    live.start()
    live.finish("hello", "en")
    live.start()
    live.finish("scroll down", "en")
    live.close()

    assert len(refreshes) == 2
    assert [event.provider for event in store.events] == ["rules", "rules"]
    assert all(event.first_ms is not None and event.actions == 1 for event in store.events)
    assert "hello" not in repr(store.events)


def test_a_cancelled_draft_still_used_the_cloud_but_its_late_reply_does_not_change_the_next_route() -> None:
    store = MemoryRecorder()
    measurement = Measurement(store)
    measurement.sent()
    measurement.finish(LiveReport(), False)

    measurement.begin()
    measurement.model(Event("model", "claude", "sonnet", outcome="cancelled"))
    measurement.finish(LiveReport(), False)
    measurement.close()

    assert [event.provider for event in store.events] == ["cloud", "claude", "rules"]


def test_cancel_excludes_empty_taps_and_counts_an_abandoned_request_once() -> None:
    store = MemoryRecorder()
    live = command(store)
    live.start()
    live.cancel()
    live.start()
    live.measurement.sent()
    live.cancel()
    live.cancel()
    live.close()

    assert store.events == [Event("command", "cloud", outcome="cancelled")]


def test_cancelling_an_unfinished_partial_does_not_require_an_action() -> None:
    store = MemoryRecorder()
    live = command(store)

    live.update("scroll", "en")
    live.cancel()
    live.close()

    assert store.events == [Event("command", "rules", outcome="cancelled")]


def test_an_abstaining_selector_counts_once_even_when_a_draft_is_discarded() -> None:
    store = MemoryRecorder()
    live = command(store)
    brain = AbstainingSelector()
    live.session.brain = brain
    live.start()

    assert list(brain.plan("en", "private words", None, [])) == []
    live.finish("hello", "en")
    live.close()

    decision, summary = store.events
    assert decision == Event("model", "local", "Qwen3-0.6B", duration_ms=30, first_ms=20,
                             input_tokens=21, output_tokens=2, cached_tokens=12)
    assert summary.provider == "local"
    assert "private" not in repr(store.events)


def test_a_vision_observation_only_keeps_known_model_names_and_token_counts() -> None:
    observation = PointerCall("/private/path", time.perf_counter(), 32).event(4)
    assert observation.model == "Pointer"
    assert observation.input_tokens == 32
    assert observation.output_tokens == 4
    assert observation.duration_ms >= 0


def test_speech_is_measured_once_including_pre_roll_without_the_silent_tail() -> None:
    live_store = MemoryRecorder()
    live = command(live_store)
    backend = Sentences("scroll down")
    backend.name = "parakeet_redecode"

    reports = list(listen(sentence(), backend, live, "en", once=True))
    live.close()

    assert len(reports) == 1
    speech, command_event = live_store.events
    assert speech.model == "Parakeet"
    assert speech.audio_seconds == pytest.approx(8 * 0.08)
    assert speech.duration_ms >= 0
    assert command_event.provider == "rules"
    assert "scroll" not in repr(live_store.events)


def test_a_command_cannot_persist_its_contents_even_on_error(tmp_path: Path) -> None:
    database = tmp_path / "usage.sqlite3"
    store = Store(database)
    measurement = Measurement(store)

    measurement.finish(LiveReport(transcript="private words", error="private detail", answer="private answer"), False)
    measurement.close()

    assert b"private" not in database.read_bytes()


def test_disabling_collection_suppresses_both_commands_and_model_calls(tmp_path: Path) -> None:
    database = tmp_path / "usage.sqlite3"
    store = Store(database)
    assert store.set_enabled(False)
    usage = Measurement(store)

    usage.sent()
    usage.model(Event("model", "chatgpt", "example"))
    usage.finish(LiveReport(), False)
    usage.close()

    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM events").fetchone() == (0,)
