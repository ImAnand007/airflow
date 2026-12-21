from __future__ import annotations

from collections.abc import Callable, Iterator

from runtime import closingbudget
import runtime.session as S
from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, Executor, Result
from runtime.longtask import Budget
from runtime.planner import Call
from runtime.safety import AllowAll
from runtime.session import Session
from runtime.session_types import FrontContext
from runtime.taskprogress import NOT_A_COMPLETION_CLAIM


class Reader:
    def pump(self, seconds: float) -> None:
        pass


class RecordingBrain:
    cloud = True
    sees_content = True

    def __init__(self, replies: list[str], on_plan: Callable[[int], None] | None = None) -> None:
        self.replies = list(replies)
        self.recorded_notes: list[list[str]] = []
        self.on_plan = on_plan
        self.last = Call()

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str],
             notes: list[str] | None = None) -> Iterator[Action]:
        if self.on_plan is not None:
            self.on_plan(len(self.recorded_notes))
        self.recorded_notes.append(list(notes or []))
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


class PressingExecutor(Executor):
    def __init__(self, reader: Reader) -> None:
        super().__init__(reader, AllowAll(), dry_run=True)
        self.ran: list[str] = []

    def run(self, action: Action, snap: Snapshot, lang: str, wait: bool = True) -> Result:
        self.ran.append(action.line())
        return Result(DONE, action.line())


class HintSession(Session):
    changed = False
    limits = {"rounds": 4, "longest_s": 600, "most_usd": 0.5}

    def _write(self, rep) -> None:
        pass

    def _read_front(self, heard) -> Snapshot:
        snapshot = screen()
        if self.changed:
            snapshot.texts.append("password")
        return snapshot

    def _front_context(self) -> FrontContext:
        return FrontContext("https://example.com")

    def _budget(self, rounds: int) -> Budget:
        return Budget(rounds, 16, limits=self.limits)


def screen() -> Snapshot:
    return Snapshot(app={"name": "X", "bundle_id": "x", "pid": 1},
                    elements=[Element(1, "AXButton", "button", "Ok", handle="h")])


def hint_session(monkeypatch, replies: list[str], *, max_rounds: int = 4,
                 on_plan: Callable[[int], None] | None = None) -> tuple[HintSession, RecordingBrain]:
    monkeypatch.setattr(S.axtree, "capture", lambda reader, **options: screen())
    brain = RecordingBrain(replies, on_plan=on_plan)
    reader = Reader()
    return HintSession(brain, PressingExecutor(reader), reader, max_rounds=max_rounds,
                       log=lambda *_: None, watch_factory=lambda: None), brain


def test_multi_step_cloud_turn_gets_one_bounded_progress_line(monkeypatch):
    session, brain = hint_session(monkeypatch, ['type #1 "hunter2"\nfocus #1\nlook', "done"])

    session.handle("do the steps", "en")

    assert len(brain.recorded_notes) == 2
    assert not any(NOT_A_COMPLETION_CLAIM in note for note in brain.recorded_notes[0])
    second = brain.recorded_notes[1]
    progress = [note for note in second if note.startswith(NOT_A_COMPLETION_CLAIM)]
    assert len(progress) == 1
    assert "hunter2" not in progress[0]
    assert "completed focus=1, type=1" in progress[0]
    assert any("In front: X" in note for note in second)


def test_long_task_near_its_ceiling_gets_the_closing_hint_with_progress(monkeypatch):
    session, brain = hint_session(monkeypatch, ['long\ntype #1 "hello"\nfocus #1\nlook', "done"])

    session.handle("do a long task", "en")

    second = brain.recorded_notes[1]
    closing = [note for note in second if note.startswith("closing ->")]
    assert closing == [closingbudget.CLOSING_HINT.format(turns=3)]
    assert any(note.startswith(NOT_A_COMPLETION_CLAIM) for note in second)


def test_short_task_without_progress_gets_no_hints(monkeypatch):
    session, brain = hint_session(monkeypatch, ["done"])

    session.handle("just answer", "en")

    notes = brain.recorded_notes[0]
    assert not any(NOT_A_COMPLETION_CLAIM in note for note in notes)
    assert not any("closing ->" in note for note in notes)


def test_screen_text_does_not_block_progress_or_closing_hints(monkeypatch):
    holder: dict[str, HintSession] = {}

    def on_plan(_turn: int) -> None:
        holder["session"].changed = True

    session, brain = hint_session(
        monkeypatch,
        ['long\ntype #1 "hunter2"\nfocus #1\nlook', "done"],
        on_plan=on_plan,
    )
    holder["session"] = session

    session.handle("do the changed steps", "en")

    assert len(brain.recorded_notes) == 2
    changed_notes = brain.recorded_notes[1]
    assert any(NOT_A_COMPLETION_CLAIM in note for note in changed_notes)
    assert any("closing ->" in note for note in changed_notes)
    assert not any("hunter2" in note for note in changed_notes)


def test_progress_survives_a_change_in_screen_text(monkeypatch):
    holder: dict[str, HintSession] = {}

    def on_plan(_turn: int) -> None:
        holder["session"].changed = False

    session, brain = hint_session(
        monkeypatch,
        ['long\ntype #1 "hunter2"\nfocus #1\nlook', "done"],
        on_plan=on_plan,
    )
    holder["session"] = session
    session.changed = True

    session.handle("do the changed steps then finish", "en")

    assert len(brain.recorded_notes) == 2
    notes = brain.recorded_notes[1]
    assert any(NOT_A_COMPLETION_CLAIM in note for note in notes)
    closing = [note for note in notes if note.startswith("closing ->")]
    assert closing == [closingbudget.CLOSING_HINT.format(turns=3)]
