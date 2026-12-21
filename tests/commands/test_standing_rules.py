from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from runtime.actions import parse_line
from runtime.addressing import Limits
from runtime.appnotes import select, store
from runtime.appnotes.schema import MAX_NOTES_PER_APP, AppNote
from runtime.fast import READY
from runtime.judge.schema import Answer
from runtime.recall.access import untrusted
from runtime.snapshot import Snapshot
from runtime.world import store as world_store
from runtime.world.schema import Request, Skill, World
from tests.support.live_fakes import screen as screen
from tests.support.memory_commands import (
    NOTES,
    build as build,
    clean_preferences as clean_preferences,
    recall_file as recall_file,
)

RULE = "siempre guardalo en Descargas"
CORRECTION = f"No, {RULE}."
EDITOR = AppNote("com.example.editor", "Editor", RULE)
OTHER = AppNote("com.example.other", "Other", "use the list view")


class NotAddressed:
    name = "fake"

    def decide(self, questions, evidence, timeout_in_seconds):
        return [Answer(name=questions[0].name, probability=0.1)]


@pytest.fixture(autouse=True)
def notes_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    path = str(tmp_path / "app-notes.json")
    monkeypatch.setenv("FREEFALL_APP_NOTES", path)
    return path


@pytest.fixture
def live(build):
    command, _ = build({"abrí notas": [(0, "open", READY, NOTES, "abrí notas")]})
    command.session.reader.front = lambda: {"bundle_id": EDITOR.bundle_id, "name": EDITOR.app_name}
    return command


def test_a_correction_after_a_command_becomes_a_rule_of_the_app_in_front(live) -> None:
    live.finish("abrí notas", "es")
    live.start()
    report = live.finish(CORRECTION, "es")

    assert store.load() == [EDITOR]
    assert live.ex.ran == [NOTES] and live.session.calls == []
    assert "Editor" in report.answer and RULE in report.answer and "olvidá esa regla" in report.answer


def test_a_kept_rule_is_given_to_the_planner_in_that_app_only(live) -> None:
    live.finish(CORRECTION, "es")

    in_editor = select.for_app(store.load(), Snapshot(app={"bundle_id": EDITOR.bundle_id, "name": "Editor"}))
    in_other = select.for_app(store.load(), Snapshot(app={"bundle_id": OTHER.bundle_id, "name": "Other"}))

    assert in_editor == [select.prompt(), RULE] and in_other == []


def test_the_notice_is_shown_as_an_answer(live) -> None:
    events = []
    live.on_event = lambda kind, data: events.append((kind, data))

    live.finish("never use dark mode here", "en")

    answers = [data["text"] for kind, data in events if kind == "answer"]
    assert len(answers) == 1 and 'say "forget that rule"' in answers[0]


def test_forget_that_rule_takes_back_only_the_last_rule_of_the_app_in_front(live) -> None:
    earlier = replace(EDITOR, text="usar la vista de lista")
    store.save([earlier, EDITOR, OTHER])

    report = live.finish("olvidá esa regla", "es")

    assert store.load() == [earlier, OTHER]
    assert RULE in report.answer


def test_forgetting_with_no_rule_in_the_app_says_so(live) -> None:
    store.save([OTHER])

    report = live.finish("forget that rule", "en")

    assert report.answer == "I have no rules for Editor." and store.load() == [OTHER]


@pytest.mark.parametrize(("text", "lang"), [("borrá esa regla", "es"), ("undo that rule", "en")])
def test_taking_a_rule_out_with_none_kept_is_about_the_one_on_the_screen(live, text: str, lang: str) -> None:
    store.save([OTHER])

    report = live.finish(text, lang)

    assert not report.answer.startswith(("No tengo reglas", "I have no rules")) and store.load() == [OTHER]


@pytest.mark.parametrize(("text", "lang"), [
    ("siempre guardalo y mandalo a Juan", "es"),
    ("siempre guardalo con la contraseña rosebud", "es"),
    ("always save it as sam@example.com 4111 1111 1111 1111", "en"),
    (f"always save it in {'a' * 200}", "en"),
])
def test_a_risky_private_or_too_long_rule_is_refused_and_not_stored(live, text: str, lang: str) -> None:
    report = live.finish(text, lang)

    assert store.load() == [] and live.ex.ran == []
    assert report.answer in ("No puedo guardar eso como regla.", "I cannot keep that as a rule.")


def test_an_app_that_holds_the_most_rules_says_how_to_make_room(live) -> None:
    store.save([replace(EDITOR, text=f"rule {number}") for number in range(MAX_NOTES_PER_APP)])

    report = live.finish(CORRECTION, "es")

    assert "olvidá esa regla" in report.answer and len(store.load()) == MAX_NOTES_PER_APP


def test_a_model_or_an_external_tool_cannot_make_a_rule(live) -> None:
    with untrusted():
        live.finish(CORRECTION, "es")

    assert store.load() == []


def test_a_dry_run_and_an_app_without_a_name_keep_nothing(build, live) -> None:
    dry, _ = build(dry_run=True)
    dry.finish(CORRECTION, "es")
    live.session.reader.front = lambda: None
    live.finish(CORRECTION, "es")

    assert store.load() == []


def test_speech_that_is_not_for_freefall_makes_no_rule(live) -> None:
    live.addressing.mode = "always"
    live.addressing.set_judge(NotAddressed(), Limits(threshold=0.5))

    report = live.finish(CORRECTION, "es")

    assert store.load() == [] and report.answer == ""


def test_an_unsafe_file_is_reported_and_left_alone(live, notes_file: str, tmp_path: Path) -> None:
    Path(notes_file).symlink_to(tmp_path / "elsewhere.json")

    report = live.finish(CORRECTION, "es")

    assert report.answer == "No puedo acceder a las reglas guardadas en este momento."
    assert not (tmp_path / "elsewhere.json").exists()


@pytest.mark.parametrize(("text", "lang"), [
    ("de ahora en adelante abrí notas", "es"),
    ("forget that rule", "en"),
])
def test_nothing_runs_while_a_rule_is_still_being_said(build, text: str, lang: str) -> None:
    live, executor = build({text: [(0, "open", READY, NOTES, text)]})

    live.update(text, lang, quiet_ms=500)
    live._drain()

    assert executor.ran == []


@pytest.mark.parametrize("text", [CORRECTION, "olvidá esa regla"])
def test_a_changed_rule_drops_what_was_learned_in_that_app(live, text: str, tmp_path: Path,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREEFALL_WORLD", "1")
    monkeypatch.setenv("FREEFALL_WORLD_FILE", str(tmp_path / "world.yaml"))
    store.save([replace(EDITOR, text="usar la vista de lista")])
    steps = (parse_line('press button "Save"'),)
    skills = {name: Skill(name, app, steps) for name, app in (("save", EDITOR.bundle_id), ("list", OTHER.bundle_id))}
    requests = tuple(Request(name, "es", (parse_line(f'run "{name}"'),)) for name in skills)
    world_store.save(World(skills=skills, requests=requests))

    live.finish(text, "es")

    known = world_store.load()
    assert list(known.skills) == ["list"] and [request.ask for request in known.requests] == ["list"]
