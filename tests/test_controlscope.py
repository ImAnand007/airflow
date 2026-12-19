from collections.abc import Iterator

from runtime.actions import Action, parse
from runtime.axtree import Snapshot
from runtime.executor import Executor
from runtime.planner import Call
from runtime.safety import AllowAll
from runtime.session import FrontContext, Report, Session


class ReadingPlanner:
    cloud: bool
    sees_content: bool
    last: Call

    def __init__(self, replies: list[str], *, cloud: bool, sees_content: bool) -> None:
        self.replies = list(replies)
        self.cloud = cloud
        self.sees_content = sees_content
        self.notes: list[list[str]] = []
        self.histories: list[list[str]] = []
        self.last = Call(provider="fake", model="fake")

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str],
             notes: list[str] | None = None) -> Iterator[Action]:
        self.notes.append(list(notes or []))
        self.histories.append(list(history))
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


class FakeReader:
    def __init__(self, text: str) -> None:
        tree = {"role": "AXWindow", "children": [
            {"role": "AXGroup", "subrole": "AXLandmarkMain", "children": [
                {"role": "AXStaticText", "value": text},
            ]},
        ]}
        self.info = {"title": "Example", "tree": tree, "focused": None}

    def front(self) -> dict:
        return {"pid": 7, "name": "Reader", "bundle_id": "com.example.Reader"}

    def window(self, pid: int, limits: object) -> tuple[dict, dict]:
        return self.info, {}

    def pump(self, seconds: float) -> None:
        pass


class ScopeSession(Session):
    def __init__(self, planner: ReadingPlanner, reader: FakeReader, snapshot: Snapshot) -> None:
        super().__init__(planner, Executor(reader, AllowAll(), dry_run=True), reader, log=lambda *_: None)
        self.snapshot = snapshot

    def _where(self, snap: Snapshot, cloud: bool, front: FrontContext | None = None) -> str:
        return ""

    def _read_front(self, heard: object) -> Snapshot:
        return self.snapshot

    def _write(self, rep: Report) -> None:
        pass


def scoped_session(planner: ReadingPlanner, page_text: str) -> ScopeSession:
    snapshot = Snapshot(app={"name": "Reader", "bundle_id": "com.example.Reader", "pid": 7})

    return ScopeSession(planner, FakeReader(page_text), snapshot)


def collected_notes(planner: ReadingPlanner) -> str:
    return "\n".join(note for turn in planner.notes for note in turn)


def test_a_controls_cloud_planner_receives_no_page_text_when_it_reads() -> None:
    secret = "page sentence only visible in the window"
    planner = ReadingPlanner(["read", "done"], cloud=True, sees_content=False)
    session = scoped_session(planner, secret)

    report = session.handle("read this page", "en", first_snap=session.snapshot)

    assert report.finished and len(planner.notes) == 2
    assert "read   -> the text is in the notes" in planner.histories[1]
    assert secret not in collected_notes(planner)


def test_a_content_cloud_planner_receives_page_text_when_it_reads() -> None:
    secret = "page sentence only visible in the window"
    planner = ReadingPlanner(["read", "done"], cloud=True, sees_content=True)
    session = scoped_session(planner, secret)

    session.handle("read this page", "en", first_snap=session.snapshot)

    assert secret in collected_notes(planner)


def test_a_local_planner_receives_page_text_when_it_reads_even_with_content_flag_off() -> None:
    secret = "page sentence only visible in the window"
    planner = ReadingPlanner(["read", "done"], cloud=False, sees_content=False)
    session = scoped_session(planner, secret)

    session.handle("read this page", "en", first_snap=session.snapshot)

    assert secret in collected_notes(planner)
