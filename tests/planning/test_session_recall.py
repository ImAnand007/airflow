from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.conversation import Conversation
from runtime.executor import DONE, Result
from runtime.guide import gate
from runtime.planner import Call
from runtime.recall import access, store
from runtime.recall.context import FENCE_TAG, RecallRequest, recall_note
from runtime.recall.schema import app_scope, fact_for, global_scope
from runtime.safety import StopFlag
from runtime.session import FrontContext, Report, Session

NOTES = "com.apple.notes"
OTHER = "com.example.other"
COMMAND = "use my saved project color"
VALUE = "maple"


class UntouchedPath:
    def __fspath__(self) -> str:
        raise AssertionError("recall storage must not be read")


@pytest.fixture(autouse=True)
def clean_preferences():
    from runtime import preferences
    preferences.reset()
    yield
    preferences.reset()


def screen(bundle: str = NOTES, texts: tuple[str, ...] = ()) -> Snapshot:
    return Snapshot(
        app={"name": "Notes", "bundle_id": bundle, "pid": 1},
        window="Window",
        elements=[Element(1, "AXButton", "button", "Ok", handle="handle")],
        texts=list(texts),
    )


class ScreenReader:
    def __init__(self, snapshot: Snapshot) -> None:
        self.current = snapshot

    def front(self) -> dict:
        return dict(self.current.app)

    def pump(self, seconds: float) -> None:
        return None


class FakeExecutor:
    dry_run = False

    def __init__(self, dry_run: bool = False) -> None:
        self.stop = StopFlag()
        self.dry_run = dry_run
        self.ran: list[str] = []

    def run(self, action: Action, path: object, lang: str, wait: bool = True) -> Result:
        self.ran.append(action.line())
        return Result(DONE, action.line())


class CloudPlanner:
    cloud = True
    sees_content = True

    def __init__(self, replies: list[str], conversation: Conversation | None = None) -> None:
        self.replies = list(replies)
        self.notes: list[list[str]] = []
        self.sent: list[list[dict]] = []
        self.conversation = conversation
        self.last = Call()

    def new_conversation(self) -> Conversation:
        self.conversation = self.conversation or Conversation("SYS")
        return self.conversation

    def plan(self, lang: str, transcript: str, snapshot: Snapshot, history: list[str],
             notes: list[str] | None = None, conversation: Conversation | None = None) -> Iterator[Action]:
        self.notes.append(list(notes or []))
        if conversation is not None:
            conversation.ask(lang, transcript, snapshot, history, notes or [], private=False, values=True,
                             cloud=True)
            self.sent.append([dict(message) for message in conversation.messages])
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


class RecallSession(Session):
    def __init__(self, planner: CloudPlanner, executor: FakeExecutor, reader: ScreenReader,
                 screens: list[Snapshot]) -> None:
        super().__init__(planner, executor, reader, max_rounds=4, log=lambda *_: None,
                         watch_factory=lambda: None)
        self.screens = screens
        self.report: Report | None = None

    def _read_front(self, heard: object) -> Snapshot:
        snapshot = self.screens[min(len(self.ex.ran), len(self.screens) - 1)]
        self.reader.current = snapshot
        return snapshot

    def _window_only(self) -> Snapshot:
        return self.reader.current

    def _where(self, snapshot: Snapshot, cloud: bool, front: FrontContext | None = None) -> str:
        return ""

    def _write(self, report: Report) -> None:
        self.report = report


def save_facts(tmp_path, monkeypatch, facts) -> str:
    path = tmp_path / "recall.json"
    store.save(facts, str(path))
    monkeypatch.setenv("FREEFALL_RECALL", str(path))
    return str(path)


def make_session(tmp_path, monkeypatch, *, replies: list[str] = ["done"], cloud: bool = True,
                 sees_content: bool = True, facts: tuple = (), screens: list[Snapshot] | None = None,
                 executor: FakeExecutor | None = None, conversation: Conversation | None = None):
    if facts:
        save_facts(tmp_path, monkeypatch, facts)
    screens = screens or [screen()]
    reader = ScreenReader(screens[0])
    brain = CloudPlanner(replies, conversation)
    brain.cloud = cloud
    brain.sees_content = sees_content
    hands = executor or FakeExecutor()
    return RecallSession(brain, hands, reader, screens), brain, hands


def joined(turns: list[list[str]]) -> str:
    return "\n".join(note for turn in turns for note in turn)


def test_a_content_cloud_planner_receives_the_explicit_recall_note(tmp_path, monkeypatch) -> None:
    session, brain, _ = make_session(tmp_path, monkeypatch,
                                     facts=(fact_for(global_scope(), "project color", VALUE),))

    session.handle(COMMAND, "en")

    notes = joined(brain.notes)
    assert f"<{FENCE_TAG}>" in notes and f"project color: {VALUE}" in notes


def test_a_local_planner_never_receives_saved_facts(tmp_path, monkeypatch) -> None:
    session, brain, _ = make_session(tmp_path, monkeypatch, cloud=False,
                                     facts=(fact_for(global_scope(), "project color", VALUE),))

    session.handle(COMMAND, "en")

    assert joined(brain.notes) == ""


def test_a_controls_only_cloud_planner_never_receives_saved_facts(tmp_path, monkeypatch) -> None:
    session, brain, _ = make_session(tmp_path, monkeypatch, sees_content=False,
                                     facts=(fact_for(global_scope(), "project color", VALUE),))

    session.handle(COMMAND, "en")

    assert joined(brain.notes) == ""


def test_an_untrusted_caller_never_receives_saved_facts(tmp_path, monkeypatch) -> None:
    path = save_facts(tmp_path, monkeypatch, (fact_for(global_scope(), "project color", VALUE),))
    session, brain, _ = make_session(tmp_path, monkeypatch)

    with access.untrusted():
        session.handle(COMMAND, "en")
        assert recall_note(RecallRequest(COMMAND, global_scope(), is_enabled=True, path=path)) == ""

    assert joined(brain.notes) == ""


def test_a_dry_run_never_receives_saved_facts(tmp_path, monkeypatch) -> None:
    session, brain, _ = make_session(tmp_path, monkeypatch, executor=FakeExecutor(dry_run=True),
                                     facts=(fact_for(global_scope(), "project color", VALUE),))

    session.handle(COMMAND, "en")

    assert joined(brain.notes) == ""


def test_a_draft_never_receives_saved_facts(tmp_path, monkeypatch) -> None:
    session, brain, _ = make_session(tmp_path, monkeypatch, replies=["done"],
                                     facts=(fact_for(global_scope(), "project color", VALUE),))

    session.handle(COMMAND, "en", first_snap=screen(), first_plan=iter(parse("press #1")))

    assert joined(brain.notes) == ""


def test_a_blind_browser_command_never_receives_saved_facts(tmp_path, monkeypatch) -> None:
    from runtime import preferences
    preferences.save(preferences.Preferences(browser_commands=True), str(tmp_path / "settings.json"))
    session, brain, _ = make_session(tmp_path, monkeypatch, screens=[screen("com.apple.Safari")],
                                     facts=(fact_for(global_scope(), "project color", VALUE),))

    session.handle(COMMAND, "en", browser_command=True)

    assert joined(brain.notes) == ""


def test_a_private_place_never_receives_saved_facts(tmp_path, monkeypatch) -> None:
    from runtime import preferences
    preferences.save(preferences.Preferences(private_apps=(NOTES,)), str(tmp_path / "settings.json"))
    session, brain, _ = make_session(tmp_path, monkeypatch,
                                     facts=(fact_for(global_scope(), "project color", VALUE),))

    session.handle(COMMAND, "en")

    assert joined(brain.notes) == ""


def test_a_guide_executor_never_receives_saved_facts(tmp_path, monkeypatch) -> None:
    gated = gate.wrap(FakeExecutor())
    gated.active = True
    session, brain, _ = make_session(tmp_path, monkeypatch, executor=gated,
                                     facts=(fact_for(global_scope(), "project color", VALUE),))

    session.handle(COMMAND, "en")

    assert joined(brain.notes) == ""


def test_a_guide_request_never_receives_saved_facts(tmp_path, monkeypatch) -> None:
    session, brain, _ = make_session(tmp_path, monkeypatch,
                                     facts=(fact_for(global_scope(), "project color", VALUE),))

    session.handle("how do I use my saved project color", "en")

    assert joined(brain.notes) == ""


def test_an_app_fact_reaches_only_its_original_bundle(tmp_path, monkeypatch) -> None:
    facts = (fact_for(app_scope(NOTES), "project color", VALUE),)
    notes_session, notes_brain, _ = make_session(tmp_path, monkeypatch, facts=facts)
    notes_session.handle(COMMAND, "en")
    other_session, other_brain, _ = make_session(tmp_path, monkeypatch, screens=[screen(OTHER)])

    other_session.handle(COMMAND, "en")

    assert f"project color: {VALUE}" in joined(notes_brain.notes)
    assert joined(other_brain.notes) == ""


def test_a_transition_stops_delivery_and_retracts_the_conversation_note(tmp_path, monkeypatch) -> None:
    session, brain, _ = make_session(
        tmp_path, monkeypatch, replies=["press #1", "done"], screens=[screen(), screen(OTHER)],
        facts=(fact_for(global_scope(), "project color", VALUE),),
        conversation=Conversation("SYS"))

    session.handle(COMMAND, "en")

    assert VALUE in joined(brain.notes[:1]) and VALUE not in joined(brain.notes[1:])
    assert any(VALUE in message["content"] for message in brain.sent[0])
    assert all(VALUE not in message["content"] for message in brain.sent[1])


def test_a_nonmatching_task_never_uses_screen_text_for_recall(tmp_path, monkeypatch) -> None:
    session, brain, _ = make_session(
        tmp_path, monkeypatch, screens=[screen(texts=(COMMAND,))],
        facts=(fact_for(global_scope(), "project color", VALUE),))

    session.handle("write the project color into the field", "en")

    assert joined(brain.notes) == ""


def test_a_nonmatching_reference_reads_no_recall_storage() -> None:
    request = RecallRequest("write the project color into the field", global_scope(),
                            is_enabled=True, path=UntouchedPath())

    assert recall_note(request) == ""
