from __future__ import annotations

import pytest

from runtime import announcing, preferences
from runtime.announcing import Replies, hush_at_stop
from runtime.realtime.fake import FakeAudioOut
from runtime.speak import Announcer, Speech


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
    return Replies(Announcer(speaker, Speech()))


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


def test_the_watch_hushes_a_reply_when_speaking_turns_off() -> None:
    hushes: list[bool] = []
    ticks = iter([False, False, True])

    announcing.watch_disabled(lambda: hushes.append(True), wait=lambda _: next(ticks))

    assert hushes == [True, True]
