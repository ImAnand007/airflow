from collections.abc import Iterator

from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.safety import StopFlag
from runtime.session import FrontContext, Report, Session


class Hands:
    dry_run = True

    def __init__(self) -> None:
        self.stop = StopFlag()


class Reader:
    def __init__(self, front: dict, ax: object | None = None) -> None:
        self._front = front
        self.ax = ax

    def front(self) -> dict:
        return self._front

    def pump(self, seconds: float) -> None:
        pass


class QuietSession(Session):
    def __init__(self, brain: object, reader: object) -> None:
        super().__init__(brain, Hands(), reader, log=lambda *_: None)

    def _write(self, report: Report) -> None:
        pass


class PlannerWithoutNotes:
    cloud = True

    def __init__(self) -> None:
        self.snapshots: list[Snapshot] = []
        self.last = None

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str]) -> Iterator[Action]:
        self.snapshots.append(snap)
        yield from parse("done")


class PlannerWithNotes:
    cloud = True

    def __init__(self) -> None:
        self.snapshots: list[Snapshot] = []
        self.given: list[list[str]] = []
        self.last = None

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str], notes: list[str]) -> Iterator[Action]:
        self.snapshots.append(snap)
        self.given.append(list(notes))
        yield from parse("done")


class LocalPlanner:
    cloud = False

    def __init__(self) -> None:
        self.snapshots: list[Snapshot] = []
        self.last = None

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str]) -> Iterator[Action]:
        self.snapshots.append(snap)
        yield from parse("done")


class BrowserAX:
    def app_element(self, pid: int) -> str:
        return "app"

    def attr_raw(self, element: str, name: str) -> str | None:
        return "window" if name == "AXFocusedWindow" else None

    def attr(self, window: str, name: str) -> str | None:
        return "https://www.afip.gob.ar/" if name == "AXDocument" else None


def mail_snapshot() -> Snapshot:
    return Snapshot(
        app={"name": "Mail", "bundle_id": "com.apple.mail", "pid": 1},
        window="Inbox",
        elements=[Element(1, "AXButton", "button", "Delete account", handle="h")],
        texts=["Secret subject"],
    )


def safari_snapshot() -> Snapshot:
    return Snapshot(
        app={"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 2},
        window="Bank",
        elements=[Element(1, "AXLink", "link", "Account balance", handle="h")],
        texts=["Private amount"],
    )


def test_cloud_planner_without_notes_never_receives_private_controls() -> None:
    planner = PlannerWithoutNotes()
    reader = Reader({"name": "Mail", "bundle_id": "com.apple.mail", "pid": 1})

    QuietSession(planner, reader).handle("delete it", "en", first_snap=mail_snapshot())

    snap = planner.snapshots[0]
    assert snap.elements == [] and snap.texts == [] and snap.window == ""


def test_cloud_planner_with_notes_gets_a_private_warning_and_no_controls() -> None:
    planner = PlannerWithNotes()
    reader = Reader({"name": "Mail", "bundle_id": "com.apple.mail", "pid": 1})

    QuietSession(planner, reader).handle("delete it", "en", first_snap=mail_snapshot())

    snap = planner.snapshots[0]
    assert snap.elements == [] and snap.texts == []
    assert "Delete account" not in snap.serialize()
    assert len(planner.given[0]) == 1 and "private place" in planner.given[0][0]


def test_private_blanking_does_not_depend_on_the_english_warning_suffix() -> None:
    class TranslatedWhereSession(QuietSession):
        def _where(self, snap: Snapshot, cloud: bool, front: FrontContext | None = None) -> str:
            return "En frente: Mail (un lugar privado)"

    planner = PlannerWithNotes()
    reader = Reader({"name": "Mail", "bundle_id": "com.apple.mail", "pid": 1})

    TranslatedWhereSession(planner, reader).handle("delete it", "es", first_snap=mail_snapshot())

    assert planner.snapshots[0].elements == [] and planner.snapshots[0].texts == []


def test_cloud_planner_without_notes_never_receives_private_page_controls() -> None:
    planner = PlannerWithoutNotes()
    reader = Reader({"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 2}, ax=BrowserAX())

    QuietSession(planner, reader).handle("pay it", "en", first_snap=safari_snapshot())

    snap = planner.snapshots[0]
    assert snap.elements == [] and snap.texts == [] and "Account balance" not in snap.serialize()


def test_local_planner_still_receives_controls_on_a_private_app() -> None:
    planner = LocalPlanner()
    reader = Reader({"name": "Mail", "bundle_id": "com.apple.mail", "pid": 1})

    QuietSession(planner, reader).handle("delete it", "en", first_snap=mail_snapshot())

    snap = planner.snapshots[0]
    assert [element.label for element in snap.elements] == ["Delete account"]
    assert snap.texts == ["Secret subject"]


def test_cloud_planner_still_receives_controls_outside_private_places() -> None:
    planner = PlannerWithoutNotes()
    reader = Reader({"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 3})
    snap = Snapshot(
        app={"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 3},
        window="Notes",
        elements=[Element(1, "AXButton", "button", "New note", handle="h")],
    )

    QuietSession(planner, reader).handle("make a note", "en", first_snap=snap)

    assert [element.label for element in planner.snapshots[0].elements] == ["New note"]
