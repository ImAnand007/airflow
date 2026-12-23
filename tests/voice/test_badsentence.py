from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.listening import listen
from tests.support.live_audio import Key, Script, Sentences
from tests.voice.test_recovery_after_failure import FakeLive

CALLS = ["start", "speech_started", "update", "should_close"]
TWO_SENTENCES = ["start", None, None, "end", "start", None, None, "end"]
KEY = [True, True, True, False, True, True, True, False]
FAILURE = "ZeroDivisionError: float division by zero"


class Waking:
    mode, open, cancelled = "wake", True, False

    def text(self, text: str, lang: str) -> str:
        return text


class BreaksOnce(FakeLive):
    def __init__(self, call: str) -> None:
        super().__init__()
        self.call, self.has_broken = call, False
        self.updated: list[str] = []

    def _break(self, call: str) -> None:
        if call == self.call and not self.has_broken:
            self.has_broken = True
            raise ZeroDivisionError("float division by zero")

    def start(self) -> None:
        super().start()
        self._break("start")

    def speech_started(self) -> None:
        self._break("speech_started")

    def update(self, text: str, *rest: object) -> None:
        self.updated.append(text)
        self._break("update")

    def should_close(self, *heard: object) -> bool:
        self._break("should_close")
        return False


@pytest.fixture(autouse=True)
def failures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("AIRFLOW_LOGS", str(tmp_path))
    return tmp_path / "failures.jsonl"


def heard(live: FakeLive, activation: object = None) -> list[str]:
    reports = listen([b"x"] * len(TWO_SENTENCES), Sentences("open notes", "open mail"), live, "en",
                     activation=activation, endpointer_factory=lambda: Script(TWO_SENTENCES))

    return [report.transcript for report in reports]


def is_free(live: FakeLive) -> bool:
    return live.command_owner.try_acquire(object())


@pytest.mark.parametrize("activation", [lambda: None, Waking], ids=["always", "wake"])
@pytest.mark.parametrize("call", CALLS)
def test_a_failure_in_one_sentence_costs_that_sentence_and_the_next_one_runs(call: str, activation: type) -> None:
    live = BreaksOnce(call)

    assert heard(live, activation()) == ["open mail"]
    assert live.has_broken and live.finished == ["open mail"]
    assert live.errors == [FAILURE] and live.cancelled == 1
    assert is_free(live)


@pytest.mark.parametrize("call", ["start", "speech_started", "update"])
def test_a_failure_while_the_key_is_held_costs_that_press_and_the_next_one_runs(call: str) -> None:
    live = BreaksOnce(call)

    assert heard(live, Key(KEY)) == ["open mail"]
    assert live.has_broken and live.finished == ["open mail"]
    assert live.errors == [FAILURE] and live.cancelled == 1


def test_the_rest_of_a_sentence_that_failed_is_never_taken_for_another_one() -> None:
    live = BreaksOnce("update")

    heard(live)

    assert live.updated.count("open notes") == 1
    assert live.starts == 2


def test_the_place_of_a_failure_is_kept_without_its_words(failures: Path) -> None:
    heard(BreaksOnce("update"))

    entry = json.loads(failures.read_text())
    assert (entry["guard"], entry["error"]) == ("listening", "ZeroDivisionError")
    assert any(place.startswith("runtime.listening:") for place in entry["frames"])
