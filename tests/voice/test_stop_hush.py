from __future__ import annotations

import gc
import threading
import weakref

import pytest

from runtime import announcing, preferences
from runtime.announcing import Replies, hush_at_stop
from runtime.realtime.fake import FakeAudioOut
from runtime.speak import Announcer, Speech, SpeechChoice


class FakeSpeaker:
    def __init__(self) -> None:
        self.stops = 0

    def say(self, text: str, language: str) -> None:
        pass

    def stop(self) -> None:
        self.stops += 1


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


def replies(speaker: FakeSpeaker) -> Replies:
    return Replies(Announcer(speaker, Speech(), SpeechChoice(is_enabled=preferences.speak_replies)))


def test_the_stop_key_silences_the_announcer_and_the_live_audio() -> None:
    speaker, audio_out = FakeSpeaker(), FakeAudioOut()

    hush_at_stop(replies(speaker), audio_out)

    assert speaker.stops == 1
    assert audio_out.stopped == 1


def test_the_stop_key_silences_the_announcer_with_no_live_audio() -> None:
    speaker = FakeSpeaker()

    hush_at_stop(replies(speaker))

    assert speaker.stops == 1


def test_the_stop_key_stops_the_live_audio_before_the_command_loop_is_built() -> None:
    audio_out = FakeAudioOut()

    hush_at_stop(None, audio_out)

    assert audio_out.stopped == 1


def test_an_event_hushes_a_reply_when_speaking_was_turned_off(tmp_path) -> None:
    speaker = FakeSpeaker()
    replies_ = replies(speaker)
    replies_.answer("Listo", "es-AR")
    preferences.save(preferences.Preferences(speak_replies=False), str(tmp_path / "settings.json"))

    replies_.notified("state", {"value": "idle"})

    assert speaker.stops == 1


def test_an_event_leaves_a_reply_alone_while_speaking_stays_on(tmp_path) -> None:
    speaker = FakeSpeaker()
    replies_ = replies(speaker)
    replies_.answer("Listo", "es-AR")
    preferences.save(preferences.Preferences(speak_replies=True), str(tmp_path / "settings.json"))

    replies_.notified("state", {"value": "idle"})

    assert speaker.stops == 0


def test_the_watch_stops_a_reply_after_speaking_is_turned_off(tmp_path) -> None:
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(), SpeechChoice(is_enabled=preferences.speak_replies))
    announcer.answer("Listo", "es-AR")
    preferences.save(preferences.Preferences(speak_replies=False), str(tmp_path / "settings.json"))

    ticks = iter([False, True])

    announcing.watch_disabled(lambda: announcer, wait=lambda _: next(ticks))

    assert speaker.stops == 1


def test_the_watch_returns_as_soon_as_the_announcer_is_gone() -> None:
    waits = 0

    def never_stops(_: float) -> bool:
        nonlocal waits
        waits += 1
        return False

    announcing.watch_disabled(lambda: None, wait=never_stops)

    assert waits == 1


def test_the_watch_does_not_keep_the_announcer_alive() -> None:
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(), SpeechChoice(is_enabled=lambda: True))
    parked = threading.Event()
    announcing.start_watch(announcer, wait=lambda _: parked.wait(timeout=2))
    reference = weakref.ref(announcer)

    del announcer
    gc.collect()

    assert reference() is None
    parked.set()


def test_the_settings_revision_changes_when_the_saved_file_is_written(tmp_path, monkeypatch) -> None:
    settings_path = str(tmp_path / "settings.json")
    monkeypatch.setenv("FREEFALL_SETTINGS", settings_path)
    preferences.save(preferences.Preferences(speak_replies=True), settings_path)
    before = announcing.settings_revision()
    preferences.save(preferences.Preferences(speak_replies=False), settings_path)

    after = announcing.settings_revision()

    assert before != after


def test_the_settings_revision_is_none_before_the_file_exists(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FREEFALL_SETTINGS", str(tmp_path / "missing.json"))

    assert announcing.settings_revision() is None
