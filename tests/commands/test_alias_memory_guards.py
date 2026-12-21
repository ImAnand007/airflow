from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path

import pytest

from runtime import preferences
from runtime.executor import DONE
from runtime.live_types import _ActionResult
from runtime.recall import access
from runtime.recollection import handler
from tests.support.live_fakes import FakeSession
from tests.support.memory_commands import (
    LINE,
    AliasRouter,
    build as build,
    clean_preferences as clean_preferences,
    recall_file as recall_file,
)

TEACH_EN = "remember that calendar is google calendar"
FORGET_EN = "forget calendar"
TEACH_ES = "cuando digo calendario abrí google calendar"
FORGET_ES = "olvidate de calendario"
ALIAS_COMMANDS = [
    (TEACH_EN, "en"),
    (FORGET_EN, "en"),
    (TEACH_ES, "es"),
    (FORGET_ES, "es"),
]


class CountingMemory:
    def __init__(self) -> None:
        self.uses: list[tuple[str, str]] = []

    def note_use(self, name: str, code: str) -> None:
        self.uses.append((name, code))


def _save_guide(tmp_path: Path) -> None:
    preferences.save(preferences.Preferences(mode="guide"), str(tmp_path / "settings.json"))


@pytest.mark.parametrize(("text", "language"), ALIAS_COMMANDS)
def test_guide_refuses_alias_teach_and_forget(build, tmp_path, text: str, language: str) -> None:
    _save_guide(tmp_path)
    router = AliasRouter(LINE)
    router._memory.aliases["calendario"] = LINE
    live, executor = build(router=router)
    cloud = FakeSession()
    live.cloud = cloud

    report = live.finish(text, language)

    assert report.answer == handler.message(language, "refused")
    assert report.actions == [] and report.finished and live.last_run is None
    assert router._memory.teaches == [] and router._memory.forgets == []
    assert router._memory.aliases == {"calendario": LINE}
    assert executor.ran == [] and cloud.calls == []


@pytest.mark.parametrize(("text", "language"), ALIAS_COMMANDS)
def test_untrusted_context_refuses_alias_teach_and_forget(build, text: str, language: str) -> None:
    router = AliasRouter(LINE)
    router._memory.aliases["calendario"] = LINE
    live, executor = build(router=router)
    cloud = FakeSession()
    live.cloud = cloud

    with access.untrusted():
        report = live.finish(text, language)

    assert access.trusted() is True
    assert report.answer == handler.message(language, "refused")
    assert report.actions == [] and report.finished and live.last_run is None
    assert router._memory.teaches == [] and router._memory.forgets == []
    assert router._memory.aliases == {"calendario": LINE}
    assert executor.ran == [] and cloud.calls == []


@pytest.mark.parametrize("guard", ["guide", "untrusted", "stop"])
def test_guarded_contexts_do_not_count_alias_use(build, tmp_path, guard: str) -> None:
    router = AliasRouter(LINE)
    memory = CountingMemory()
    router._memory = memory
    live, _ = build(router=router)
    live.remembered = {0: "calendario"}
    live.fired = {0: LINE}
    live.fired_text = {0: "abrí calendario"}
    live.results = [_ActionResult(LINE, DONE, "", None, 0.0, 1.0)]
    context = nullcontext()
    if guard == "guide":
        _save_guide(tmp_path)
    elif guard == "untrusted":
        context = access.untrusted()
    else:
        live.ex.stop.set()

    with context:
        live._count_uses("es")

    assert memory.uses == []


@pytest.mark.parametrize(("text", "line"), [(TEACH_ES, "remember"), (FORGET_ES, 'forget "calendario"')])
def test_dry_run_alias_changes_report_without_mutating(build, text: str, line: str) -> None:
    router = AliasRouter(LINE)
    live, executor = build(router=router, dry_run=True)

    report = live.finish(text, "es")

    assert [(entry["line"], entry["status"]) for entry in report.actions] == [(line, "dry_run")]
    assert router._memory.teaches == [] and router._memory.forgets == []
    assert executor.ran == []
