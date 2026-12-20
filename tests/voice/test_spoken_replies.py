from __future__ import annotations

import pytest

from runtime import preferences
from runtime.fast import BRAIN
from runtime.live import LiveCommand
from runtime.session import Report
from runtime.speak import Announcer, Speech, SpeechChoice
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession
from tests.support.live_fakes import screen as screen

TEXT = "name three planets"
TABLE = {TEXT: [(0, "answer", BRAIN, None, TEXT)]}


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


class FakeSpeaker:
    def __init__(self) -> None:
        self.said: list[tuple[str, str]] = []
        self.stops = 0

    def say(self, text: str, language: str) -> None:
        self.said.append((text, language))

    def stop(self) -> None:
        self.stops += 1


class AnsweringSession(FakeSession):
    def handle(self, transcript, lang, t0=None, history=None, first_snap=None, forbid=(), look=False, permit=None,
               max_rounds=None, first_plan=None, sight=False, first_picture=None) -> Report:
        rep = Report(lang=lang, transcript=transcript)
        rep.answer = "Todo bien"
        return rep


@pytest.fixture
def speaking():
    speaker = FakeSpeaker()
    session = AnsweringSession()
    lc = LiveCommand(session, FakeExecutor(), router=FakeRouter(TABLE), log=lambda *_: None,
                     decide=lambda note: None,
                     announcer=Announcer(speaker, Speech(), SpeechChoice(is_enabled=lambda: True)))
    return lc, speaker


def test_an_answer_the_session_reports_is_spoken_once(speaking) -> None:
    lc, speaker = speaking

    report = lc.finish(TEXT, "en")

    assert report.answer == "Todo bien"
    assert speaker.said == [("Todo bien", "en")]


def test_a_new_utterance_hushes_the_announcer(speaking) -> None:
    lc, speaker = speaking
    lc.finish(TEXT, "en")

    lc.speech_started()

    assert speaker.stops == 1


def test_the_stop_flag_hushes_the_announcer(speaking) -> None:
    lc, speaker = speaking
    lc.finish(TEXT, "en")

    lc.ex.stop.set()
    lc.update(TEXT, "en")

    assert speaker.stops >= 1


def test_nothing_is_spoken_when_speaking_is_off() -> None:
    speaker = FakeSpeaker()
    lc = LiveCommand(AnsweringSession(), FakeExecutor(), router=FakeRouter(TABLE), log=lambda *_: None,
                     decide=lambda note: None,
                     announcer=Announcer(speaker, Speech(enabled=False), SpeechChoice(is_enabled=lambda: True)))

    lc.finish(TEXT, "en")

    assert speaker.said == []
