from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import pytest

from runtime import preferences, recent
from runtime.actions import Action, parse
from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.conversation import Conversation
from runtime.executor import Result
from runtime.recall import access
from runtime.recall.schema import fact_for, global_scope
from tests.planning.test_session_recall import (
    COMMAND,
    OTHER,
    VALUE,
    FakeExecutor,
    joined,
    make_session,
    screen,
)


@pytest.fixture(autouse=True)
def clean_preferences() -> Iterator[None]:
    preferences.reset()
    yield
    preferences.reset()


class RecordingBrain:
    cloud = True
    sees_content = True

    def __init__(self) -> None:
        self.notes: list[list[str]] = []

    def plan(self, lang: str, transcript: str, snapshot: Snapshot | None, history: list[str],
             notes: list[str] | None = None) -> Iterator[Action]:
        self.notes.append(list(notes or []))
        return iter(())


class RecentSession:
    def __init__(self) -> None:
        self.brain = RecordingBrain()


class TurningGuided(FakeExecutor):
    active = False

    def run(self, action: Action, path: object, lang: str, wait: bool = True) -> Result:
        result = super().run(action, path, lang, wait)
        self.active = True
        return result


def test_untrusted_multi_round_recall_never_reaches_the_notes_or_conversation(tmp_path, monkeypatch) -> None:
    session, brain, _ = make_session(
        tmp_path, monkeypatch, replies=["press #1", "done"], screens=[screen(), screen()],
        facts=(fact_for(global_scope(), "project color", VALUE),), conversation=Conversation("SYS"))

    with access.untrusted():
        session.handle(COMMAND, "en")

    assert joined(brain.notes) == ""
    assert all(VALUE not in message["content"] for sent in brain.sent for message in sent)


def test_controls_only_multi_round_recall_never_reaches_the_notes_or_conversation(tmp_path, monkeypatch) -> None:
    session, brain, _ = make_session(
        tmp_path, monkeypatch, replies=["press #1", "done"], screens=[screen(), screen()],
        sees_content=False, facts=(fact_for(global_scope(), "project color", VALUE),),
        conversation=Conversation("SYS"))

    session.handle(COMMAND, "en")

    assert joined(brain.notes) == ""
    assert all(VALUE not in message["content"] for sent in brain.sent for message in sent)


def test_a_private_transition_retracts_the_recall_note_from_the_conversation(tmp_path, monkeypatch) -> None:
    preferences.save(preferences.Preferences(private_apps=(OTHER,)), str(tmp_path / "settings.json"))
    session, brain, _ = make_session(
        tmp_path, monkeypatch, replies=["press #1", "done"], screens=[screen(), screen(OTHER)],
        facts=(fact_for(global_scope(), "project color", VALUE),), conversation=Conversation("SYS"))

    session.handle(COMMAND, "en")

    assert VALUE in joined(brain.notes[:1]) and VALUE not in joined(brain.notes[1:])
    assert any(VALUE in message["content"] for message in brain.sent[0])
    assert all(VALUE not in message["content"] for sent in brain.sent[1:] for message in sent)


def test_a_guide_transition_retracts_the_recall_note_from_the_conversation(tmp_path, monkeypatch) -> None:
    session, brain, _ = make_session(
        tmp_path, monkeypatch, replies=["press #1", "done"], screens=[screen(), screen()],
        executor=TurningGuided(), facts=(fact_for(global_scope(), "project color", VALUE),),
        conversation=Conversation("SYS"))

    session.handle(COMMAND, "en")

    assert VALUE in joined(brain.notes[:1]) and VALUE not in joined(brain.notes[1:])
    assert all(VALUE not in message["content"] for sent in brain.sent[1:] for message in sent)


def test_a_replanned_draft_task_never_delivers_the_recall_note_on_later_rounds(tmp_path, monkeypatch) -> None:
    session, brain, _ = make_session(
        tmp_path, monkeypatch, replies=["done"], screens=[screen(), screen()],
        facts=(fact_for(global_scope(), "project color", VALUE),), conversation=Conversation("SYS"))

    session.handle(COMMAND, "en", first_snap=screen(), first_plan=iter(parse("look")))

    assert brain.notes and VALUE not in joined(brain.notes)
    assert all(VALUE not in message["content"] for sent in brain.sent for message in sent)


@pytest.mark.xfail(
    reason="recent notes to untrusted planners keep quoted actions from a prior recall turn",
    strict=True,
)
def test_an_untrusted_follow_up_does_not_receive_a_prior_fact_value_through_recent_notes(
    tmp_path, monkeypatch,
) -> None:
    snapshot = replace(screen(), binding=Binding("Notes"))
    session, brain, _ = make_session(
        tmp_path, monkeypatch, replies=[f'open_url "https://example.org/{VALUE}"\ndone'], screens=[snapshot],
        facts=(fact_for(global_scope(), "project color", VALUE),))
    report = session.handle(COMMAND, "en")
    assert VALUE in joined(brain.notes)
    store = recent.Recent(clock=lambda: 0.0)
    store.record(snapshot, recent.Exchange.of(COMMAND, report, False))
    use = store.use("none", snapshot, planner=object())
    follow_up = RecentSession()

    with access.untrusted(), store.attached(follow_up, use):
        list(follow_up.brain.plan("en", "now put it there", None, [], []))

    assert VALUE not in "\n".join(follow_up.brain.notes[0])
