from __future__ import annotations

import pytest

from runtime.fast import BRAIN, READY
from runtime.live import LiveCommand
from tests.support.live_fakes import FakeExecutor, FakeReader, FakeRouter, FakeSession
from tests.support.local_draft_fakes import Selector, Trigger, install_screen, make, speak

TEACH = "cuando digo calendario abrí google calendar"
TEACH_PREFIX = "cuando digo calendario"
FORGET = "olvidate de calendario"
REMEMBER = "remember that project name is maple"
LINE = 'open_url "https://calendar.google.com"'


@pytest.fixture(autouse=True)
def screen(monkeypatch, tmp_path):
    install_screen(monkeypatch)
    monkeypatch.setenv("FREEFALL_RECALL", str(tmp_path / "recall.json"))


class FakeMemory:
    def __init__(self) -> None:
        self.aliases: dict[str, str] = {}
        self.teaches: list[str] = []
        self.forgets: list[tuple[str, str]] = []

    def teach(self, text: str, code: str, resolver) -> str | None:
        self.teaches.append(text)
        line = resolver("google calendar", code)
        if line is None:
            return None
        self.aliases["calendario"] = line
        return line

    def forget(self, name: str, code: str) -> bool:
        self.forgets.append((name, code))
        return self.aliases.pop(name, None) is not None


class AliasRouter(FakeRouter):
    def __init__(self) -> None:
        super().__init__({})
        self._memory = FakeMemory()

    def resolve(self, words: str, code: str) -> str | None:
        return LINE


class RecordingRecent:
    def __init__(self) -> None:
        self.records = []

    def record(self, *args) -> None:
        self.records.append(args)


class RecordingMeasurement:
    def __init__(self) -> None:
        self.finished = False
        self.cancelled = []

    def finish(self, *args) -> None:
        self.finished = True

    def cancel(self, *args) -> None:
        self.cancelled.append(args)

    def close(self) -> None:
        return None


@pytest.mark.parametrize(("text", "language"), [
    (TEACH, "es"),
    ("when i say calendario open google calendar", "en"),
])
def test_a_legacy_alias_turn_stays_out_of_recent_usage_and_repeat(text: str, language: str) -> None:
    notes = []
    session = FakeSession()
    live = LiveCommand(session, FakeExecutor(), router=AliasRouter(), log=lambda *_: None,
                       decide=notes.append)
    live.start()
    recent, measurement = RecordingRecent(), RecordingMeasurement()
    live.recent, live.measurement = recent, measurement
    live.last_run = object()

    report = live.finish(text, language)

    assert report.finished
    assert notes == [] and recent.records == [] and not measurement.finished
    assert live.last_run is None and session.calls == []
    assert [entry["line"] for entry in report.actions] == ["remember: " + LINE]
    live.close()


def test_a_legacy_alias_turn_clears_the_local_draft_queue() -> None:
    class RecordingDrafts:
        reset_count = 0

        def reset(self) -> None:
            self.reset_count += 1

    live = LiveCommand(FakeSession(), FakeExecutor(), router=AliasRouter(), log=lambda *_: None,
                       decide=lambda note: None)
    live.start()
    drafts = RecordingDrafts()
    live.local_drafts = drafts

    live.finish(FORGET, "es")

    assert drafts.reset_count >= 1
    live.close()


@pytest.mark.parametrize(("text", "language"), [
    (TEACH, "es"),
    (TEACH_PREFIX, "es"),
    (FORGET, "es"),
    ("when i say calendario open google calendar", "en"),
    ("when i say calendario", "en"),
    (REMEMBER, "en"),
])
def test_local_memory_speech_never_queues_a_draft(text: str, language: str) -> None:
    selector = Selector(["press #2"])
    live, executor, _ = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    speak(live, text, lang=language)

    assert selector.asked == [] and live.local_drafts.asks == 0 and executor.ran == []
    live.close()


def test_an_ordinary_command_is_still_drafted_while_speaking() -> None:
    text = "open the file"
    selector = Selector(["press #2"])
    live, _, _ = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    speak(live, text)

    assert [asked for asked, _, _ in selector.asked] == [text]
    live.close()


@pytest.mark.parametrize("text", [TEACH, FORGET, REMEMBER])
def test_memory_speech_is_not_closed_early_by_the_trigger(text: str) -> None:
    live, _, _ = make({text: [(0, "other", BRAIN, None, text)]}, trigger=Trigger(act=True))

    assert live.should_close(text, "es" if text != REMEMBER else "en", 500.0) is False
    live.close()


def test_a_memory_turn_stays_local_when_lessons_are_allowed() -> None:
    class BundledReader(FakeReader):
        def front(self):
            return {"name": "Notes", "path": "/Applications/Notes.app", "bundle_id": "com.apple.Notes", "pid": 1}

    session = FakeSession()
    session.reader = BundledReader()
    live = LiveCommand(session, FakeExecutor(), router=FakeRouter({}), log=lambda *_: None,
                       decide=lambda note: None)
    live._lesson_allowed = True
    live.start()

    report = live.finish(REMEMBER, "en")

    assert report.answer and report.finished
    assert session.calls == [] and live.last_run is None
    live.close()


@pytest.mark.parametrize(("text", "language"), [(REMEMBER, "en"), (TEACH_PREFIX, "es"), (FORGET, "es")])
def test_a_cancelled_memory_request_is_not_counted_as_usage(text: str, language: str) -> None:
    live = LiveCommand(FakeSession(), FakeExecutor(), router=FakeRouter({}), log=lambda *_: None,
                       decide=lambda note: None)
    live.start()
    measurement = RecordingMeasurement()
    live.measurement = measurement

    live.update(text, language, quiet_ms=500)
    live.cancel()

    assert measurement.cancelled == [] and not measurement.finished
    live.close()


def test_a_recollection_turn_keeps_its_local_answer_and_never_calls_the_planner() -> None:
    cloud = FakeSession()
    live = LiveCommand(FakeSession(), FakeExecutor(), router=FakeRouter({
        REMEMBER: [(0, "open", READY, 'open_app "Notes"', "open notes")],
    }), log=lambda *_: None, decide=lambda note: None)
    live.cloud = cloud
    live.start()

    report = live.finish(REMEMBER, "en")

    assert report.answer and report.finished
    assert cloud.calls == [] and live.last_run is None
    live.close()


@pytest.mark.parametrize(("language", "text"), [
    ("en", "remember that project name is"),
    ("es", "recordá que el código del proyecto es"),
])
def test_a_malformed_memory_turn_stays_local(language: str, text: str) -> None:
    cloud, executor = FakeSession(), FakeExecutor()
    live = LiveCommand(FakeSession(), executor, router=FakeRouter({}), log=lambda *_: None,
                       decide=lambda note: None)
    live.cloud = cloud
    live.start()

    report = live.finish(text, language)

    assert report.answer and report.finished and report.actions == []
    assert cloud.calls == [] and executor.ran == [] and live.last_run is None
    live.close()
