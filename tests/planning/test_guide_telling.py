from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from action.ruled import RulesOnly
from runtime import lang, me, preferences
from runtime.fast import BRAIN, READY
from runtime.guide import gate
from runtime.guide.telling import GUIDING_KEY
from runtime.live import LiveCommand
from tests.support.live_fakes import FakeExecutor, FakeReader, FakeRouter
from tests.support.live_fakes import screen as screen
from tests.support.longtask_fakes import BoardSession

OPENED, RECIPE, SHOWN = "open notes", "volume up", "show me"
RULES = {
    OPENED: [(0, "open", READY, 'open_app "Notes"', OPENED)],
    RECIPE: [(0, "recipe", READY, None, RECIPE, 0, "", 0, ("key volumeup",))],
    SHOWN: [(0, "recipe", READY, None, SHOWN, 0, "", 0, ('draw circle #2 "Here"',))],
    "hum": [(0, "other", BRAIN, None, "hum")],
}


@pytest.fixture(autouse=True)
def fresh_preferences(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("AIRFLOW_SETTINGS", str(tmp_path / "settings.json"))
    preferences.reset()
    yield
    preferences.reset()


def finish(request_text: str, language: str, mode: str) -> tuple[FakeExecutor, str]:
    preferences.save(preferences.Preferences(mode=mode))
    executor = FakeExecutor()
    gated = gate.wrap(executor)
    session = BoardSession(RulesOnly(), rounds=4)
    session.ex, session.reader = gated, FakeReader()
    live = LiveCommand(session, gated, router=FakeRouter(RULES), log=lambda *_: None, decide=lambda note: None,
                       vault_factory=lambda: me.Vault({}))
    try:
        return executor, live.finish(request_text, language).error
    finally:
        live.close()


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("request_text", [OPENED, RECIPE])
def test_what_guide_mode_keeps_a_rule_from_doing_is_told_in_the_language_of_the_person(
        language: str, request_text: str) -> None:
    executor, error = finish(request_text, language, "guide")

    assert executor.ran == []
    assert error == lang.warning_words(language, GUIDING_KEY) != ""


def test_guide_mode_says_nothing_of_the_kind_when_something_was_shown() -> None:
    executor, error = finish(SHOWN, "en", "guide")

    assert executor.ran == ['draw circle #2 "Here"'] and error == ""


def test_acting_is_never_told_as_guiding() -> None:
    executor, error = finish(OPENED, "en", "act")

    assert executor.ran == ['open_app "Notes"'] and error == ""
