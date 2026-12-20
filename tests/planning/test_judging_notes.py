from __future__ import annotations

from runtime.actions import parse
from runtime.appnotes import store
from runtime.appnotes.schema import AppNote
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.judging.desk import Desk
from runtime.planner import Call
from tests.planning.test_judging_completion import Judge, JudgedBoard, judging_for
from tests.planning.test_longtask import BoardSession, Planner

NOTE_TEXT = "The board is in the second tab"


class NotesPlanner(Planner):
    def __init__(self, replies) -> None:
        super().__init__(replies)
        self.notes: list[list[str]] = []

    def plan(self, lang, transcript, snap, history, notes=None, picture=None, system=None):
        """Record the notes the session gives this round and replay the next reply."""
        self.notes.append(list(notes or []))
        self.turns.append({"picture": picture, "history": list(history)})
        self.last = Call(provider="fake", model="fake")

        yield from parse(self.replies.pop(0) if self.replies else "done")


def test_the_notes_of_the_app_in_front_reach_the_planner(monkeypatch, tmp_path) -> None:
    path = str(tmp_path / "notes.json")
    store.save([AppNote(bundle_id="com.google.Chrome", app_name="Chrome", text=NOTE_TEXT)], path)
    monkeypatch.setenv("FREEFALL_APP_NOTES", path)
    planner = NotesPlanner(["done"])
    session = JudgedBoard(planner, Judge({"task_done": 0.9}))

    session.handle("play a game", "en")

    assert len(planner.notes) == 1
    assert any(NOTE_TEXT in note for note in planner.notes[0])


def test_a_private_round_is_given_no_notes_of_the_app_in_front(monkeypatch, tmp_path) -> None:
    path = str(tmp_path / "notes.json")
    store.save([AppNote(bundle_id="com.apple.mail", app_name="Mail", text=NOTE_TEXT)], path)
    monkeypatch.setenv("FREEFALL_APP_NOTES", path)
    planner = NotesPlanner(["done"])
    session = PrivateBoard(planner, Judge({"task_done": 0.9}))

    session.handle("play a game", "en")

    assert planner.notes and all(NOTE_TEXT not in note for note in planner.notes[0])


class PrivateReader:
    def front(self) -> dict:
        return {"name": "Mail", "bundle_id": "com.apple.mail", "pid": 3}

    def pump(self, seconds: float) -> None:
        pass


class PrivateBoard(BoardSession):
    def __init__(self, brain: Planner, judge: Judge, rounds: int = 3) -> None:
        super().__init__(brain, rounds)
        self._judging = Desk(brain, judging_for(judge))
        self.reader = PrivateReader()

    def _read_front(self, heard: object) -> Snapshot:
        return Snapshot(app={"name": "Mail", "bundle_id": "com.apple.mail", "pid": 3}, window="Inbox",
                        elements=[Element(1, "AXRow", "row", "Subject line")], binding=Binding("inbox"))

    def _where(self, snapshot, cloud: bool, front=None) -> str:
        return ""

    def _write(self, report) -> None:
        self.judging.record(report)
