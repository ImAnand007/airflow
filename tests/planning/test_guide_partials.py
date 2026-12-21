from __future__ import annotations

import threading

import pytest

from runtime import preferences
from runtime.fast import READY, Router
from runtime.guide import gate
from runtime.live import LiveCommand
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession


TEXT = "open notes"
LINE = 'open_app "Notes"'


@pytest.fixture
def command():
    preferences.reset()
    executor = FakeExecutor()
    gated = gate.wrap(executor)
    router = Router(apps_index=lambda: {"notes": "/Applications/Notes.app"},
                    apps_resolve=lambda *args, **kwargs: None, is_folder=lambda path: False)
    live = LiveCommand(FakeSession(), gated, router=router, log=lambda *_: None, decide=lambda _: None)
    yield live, executor
    live.close()
    preferences.reset()


def test_saved_guide_blocks_a_rule_matched_before_the_transcript_ends(command, tmp_path) -> None:
    live, executor = command
    preferences.save(preferences.Preferences(mode="guide"), str(tmp_path / "settings.json"))
    live.start()
    assert live.guide.is_active()

    live.update(TEXT, "en", quiet_ms=500)
    live._drain()

    assert executor.ran == []
    assert live.results[0].status == "failed"


def test_switching_to_guide_during_speech_blocks_the_next_partial_action(command, tmp_path) -> None:
    live, executor = command
    live.start()
    live.update("open", "en")
    preferences.save(preferences.Preferences(mode="guide"), str(tmp_path / "settings.json"))

    live.update(TEXT, "en", quiet_ms=500)
    live._drain()

    assert executor.ran == []
    assert live.results[0].status == "failed"


def test_switching_to_act_during_speech_allows_the_next_partial_action(command, tmp_path) -> None:
    live, executor = command
    path = str(tmp_path / "settings.json")
    preferences.save(preferences.Preferences(mode="guide"), path)
    live.start()
    preferences.save(preferences.Preferences(mode="act"), path)

    live.update(TEXT, "en", quiet_ms=500)
    live._drain()

    assert executor.ran == [LINE]


def test_switching_to_guide_blocks_an_action_already_waiting_in_the_queue(tmp_path) -> None:
    entered, release = threading.Event(), threading.Event()

    class WaitingExecutor(FakeExecutor):
        def run(self, action, snap, lang, wait=True):
            result = super().run(action, snap, lang, wait)
            if action.line() == "key cmd+a":
                entered.set()
                release.wait(5)
            return result

    preferences.reset()
    executor = WaitingExecutor()
    gated = gate.wrap(executor)
    text = "select and copy"
    table = {text: [(0, "other", READY, "key cmd+a", "select"),
                    (1, "other", READY, "key cmd+c", "copy")]}
    live = LiveCommand(FakeSession(), gated, router=FakeRouter(table), log=lambda *_: None, decide=lambda _: None)
    try:
        live.update(text, "en")
        live.update(text, "en", quiet_ms=500)
        assert entered.wait(5)
        preferences.save(preferences.Preferences(mode="guide"), str(tmp_path / "settings.json"))

        release.set()
        live._drain()

        assert executor.ran == ["key cmd+a"]
    finally:
        release.set()
        live.close()
        preferences.reset()


def test_a_guide_question_does_not_block_the_next_act_mode_command(command) -> None:
    live, executor = command
    live.guide.set("how do I change the wallpaper", "en")
    live.start()

    live.update(TEXT, "en", quiet_ms=500)
    live._drain()

    assert executor.ran == [LINE]


def test_a_how_to_question_can_follow_an_action_fired_from_its_partial_words(command) -> None:
    live, executor = command

    live.update(TEXT, "en", quiet_ms=500)
    live._drain()
    live.finish("how do I open notes", "en")

    assert executor.ran == [LINE]
    assert live.guide.is_active()
