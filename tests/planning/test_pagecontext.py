from collections.abc import Iterator

from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.safety import StopFlag
from runtime.session import Report, Session


class Hands:
    dry_run = True

    def __init__(self) -> None:
        self.stop = StopFlag()


class Reader:
    def __init__(self, front: dict, page_text: str = "") -> None:
        self._front = front
        self.page_text = page_text
        self.window_reads = 0

    def front(self) -> dict:
        return self._front

    def pump(self, seconds: float) -> None:
        pass

    def window(self, pid: int, limits: object) -> tuple[dict, dict]:
        self.window_reads += 1
        tree = {"role": "AXWindow", "children": [
            {"role": "AXGroup", "subrole": "AXLandmarkMain", "children": [
                {"role": "AXStaticText", "value": self.page_text},
            ]},
        ]}

        return {"title": "Example", "tree": tree, "focused": None}, {}


class QuietSession(Session):
    def __init__(self, brain: object, reader: object) -> None:
        super().__init__(brain, Hands(), reader, log=lambda *_: None)

    def _write(self, report: Report) -> None:
        pass

    @staticmethod
    def _browser_note() -> str:
        return ""


class PlannerWithoutNotes:
    cloud = True
    sees_content = True

    def __init__(self) -> None:
        self.snapshots: list[Snapshot] = []
        self.last = None

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str]) -> Iterator[Action]:
        self.snapshots.append(snap)
        yield from parse("done")


class PlannerWithNotes:
    cloud = True
    sees_content = True

    def __init__(self) -> None:
        self.snapshots: list[Snapshot] = []
        self.given: list[list[str]] = []
        self.last = None

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str],
             notes: list[str]) -> Iterator[Action]:
        self.snapshots.append(snap)
        self.given.append(list(notes))
        yield from parse("done")


class LocalPlanner(PlannerWithoutNotes):
    cloud = False


class LocalPlannerWithNotes(PlannerWithNotes):
    cloud = False


class CountingFrontSession(QuietSession):
    def __init__(self, brain: object, reader: object, urls: list[str]) -> None:
        super().__init__(brain, reader)
        self.urls = urls
        self.front_reads = 0

    def _front_url(self) -> str | None:
        self.front_reads += 1
        index = min(self.front_reads - 1, len(self.urls) - 1)

        return self.urls[index]


class FailingFrontSession(QuietSession):
    def _front_url(self) -> str | None:
        raise RuntimeError("front address unavailable")


def safari_snapshot() -> Snapshot:
    return Snapshot(
        app={"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 2},
        window="Bank",
        elements=[Element(1, "AXLink", "link", "Account balance", handle="h")],
        texts=["Private amount"],
    )


def test_cloud_step_reads_the_front_url_once_for_location() -> None:
    planner = PlannerWithNotes()
    reader = Reader({"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 2})
    session = CountingFrontSession(
        planner, reader, ["https://www.afip.gob.ar/", "https://example.org/"],
    )

    session.handle("pay it", "en", first_snap=safari_snapshot())

    snap = planner.snapshots[0]
    assert session.front_reads == 1
    assert [element.label for element in snap.elements] == ["Account balance"]
    assert planner.given[0][0].startswith("In front: Safari - page https://www.afip.gob.ar/")
    assert "example.org" not in planner.given[0][0]


def test_local_planner_without_notes_does_not_probe_the_front_url() -> None:
    planner = LocalPlanner()
    reader = Reader({"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 3})
    session = CountingFrontSession(planner, reader, ["https://example.org/"])
    snapshot = Snapshot(
        app={"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 3},
        elements=[Element(1, "AXButton", "button", "New note", handle="h")],
    )

    session.handle("make a note", "en", first_snap=snapshot)

    assert session.front_reads == 0
    assert [element.label for element in planner.snapshots[0].elements] == ["New note"]


def test_local_planner_with_notes_reads_the_front_url_once() -> None:
    planner = LocalPlannerWithNotes()
    reader = Reader({"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 3})
    session = CountingFrontSession(planner, reader, ["https://example.org/"])
    snapshot = Snapshot(
        app={"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 3},
        window="Notes",
        elements=[Element(1, "AXButton", "button", "New note", handle="h")],
    )

    session.handle("make a note", "en", first_snap=snapshot)

    assert session.front_reads == 1
    assert planner.given[0][0].startswith("In front: Notes - window \"Notes\" - page https://example.org/")
    assert [element.label for element in planner.snapshots[0].elements] == ["New note"]


def test_a_cloud_step_survives_a_front_probe_that_raises() -> None:
    planner = PlannerWithNotes()
    reader = Reader({"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 2})

    FailingFrontSession(planner, reader).handle("pay it", "en", first_snap=safari_snapshot())

    snap = planner.snapshots[0]
    assert [element.label for element in snap.elements] == ["Account balance"]
    assert len(planner.given[0]) == 1
    assert planner.given[0][0].startswith("In front: Safari")
    assert "https://" not in planner.given[0][0]


def test_cloud_read_returns_public_page_text() -> None:
    reader = Reader({"name": "Reader", "bundle_id": "com.example.Reader", "pid": 7},
                    page_text="public words")
    session = QuietSession(PlannerWithNotes(), reader)

    note, rows = session._read(True)

    assert "public words" in note and rows == ["Example", "public words"]
    assert reader.window_reads == 1
