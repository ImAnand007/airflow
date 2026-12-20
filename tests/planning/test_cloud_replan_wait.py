from __future__ import annotations

import pytest

from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, Result
from runtime.planner import Call
from runtime.replanwait import RoundState
from runtime.safety import StopFlag
from runtime.session import Session

APP = {"name": "X", "bundle_id": "x", "pid": 7}
NOTES_APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 4}
BROWSER_APP = {"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 8}
PAGE_URL = "https://example.com/bread"
RESEARCH_REQUEST = "search the web for bread instructions and write them in this note in Apple Notes"
NOTE_TEXT = "Bread instructions and detailed recipe steps for baking at home. Source: https://example.com/bread"


class Brain:
    cloud = True
    sees_content = True

    def __init__(self, replies: list[str]) -> None:
        self.replies, self.snaps, self.last = list(replies), [], Call()

    def plan(self, lang, transcript, snap, history, notes=None):
        self.snaps.append(snap)
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


class Hands:
    dry_run = False

    def __init__(self, reader: "Reader | None" = None) -> None:
        self.stop, self.ran, self.labels, self.reader = StopFlag(), [], [], reader

    def run(self, action: Action, snap: Snapshot, lang: str, wait: bool = True) -> Result:
        self.ran.append(action.line())
        target = snap.get(action.target) if action.target is not None else None
        self.labels.append(target.label if target is not None else "")
        if self.reader is not None and action.verb == "type" and action.text:
            self.reader.editor_text += action.text
        return Result(DONE, action.line())


class Reader:
    def __init__(self) -> None:
        self.pumps, self.front_app, self.editor_text, self.ax = [], APP, "", self
        self.seconds = 0.0

    def pump(self, seconds: float) -> None:
        self.pumps.append(round(seconds, 6))
        self.seconds += seconds

    def front(self) -> dict:
        return self.front_app

    def attr_raw(self, handle: str, name: str) -> object:
        assert handle == "editor"
        return {"AXValue": self.editor_text, "AXSelectedText": "",
                "AXSelectedTextRange": (len(self.editor_text), 0)}[name]


class Watch:
    def __init__(self, says: str = "quiet", *, alive: bool = True,
                 sleeps: tuple[float, ...] = (), fail: bool = False) -> None:
        self.says, self.alive, self.sleeps, self.fail, self.asked = says, alive, sleeps, fail, []

    def mark(self) -> int:
        return 11

    def settle(self, mark, first_s, quiet_s, timeout_s, sleep):
        self.asked.append((mark, first_s, quiet_s, timeout_s))
        if self.fail:
            raise RuntimeError("watch failed")
        for seconds in self.sleeps:
            sleep(seconds)
        return self.says


class Watches:
    def __init__(self, watch: Watch) -> None:
        self.one, self.pids = watch, []

    def watch(self, pid: int) -> Watch:
        self.pids.append(pid)
        return self.one


def snapshot(app: dict = APP, labels: tuple[str, ...] = ("Ok",)) -> Snapshot:
    elements = [Element(i + 1, "AXButton", "button", label, handle=f"h{i}") for i, label in enumerate(labels)]
    return Snapshot(app=dict(app), window="Window", elements=elements)


def notes_snapshot() -> Snapshot:
    return Snapshot(app=dict(NOTES_APP), window="Notes",
                    elements=[Element(1, "AXTextArea", "textarea", "Note", focused=True, handle="editor")])


class ReplanSession(Session):
    def __init__(self, brain, hands, reader, *, watch: Watch | None = None, app: dict = APP,
                 url: str | None = None, snapshots: list[Snapshot] | None = None,
                 settle_s: float = 0.35, max_rounds: int = 6) -> None:
        watches = None if watch is None else Watches(watch)
        super().__init__(brain, hands, reader, max_rounds=max_rounds, settle_s=settle_s,
                         log=lambda *_: None, watch_factory=lambda: watches)
        self.app, self.url, self.urls = app, url, []
        self.hands = hands
        self.snapshots, self.snapshot_reads, self.on_read = list(snapshots or []), 0, None
        self.monotonic = lambda: reader.seconds

    def _write(self, report) -> None:
        return None

    def _where(self, snap, cloud, front=None) -> str:
        return ""

    def _front_url(self) -> str | None:
        return self.urls.pop(0) if self.urls else self.url

    def _read_front(self, heard) -> Snapshot:
        self.snapshot_reads += 1
        if self.snapshots:
            return self.snapshots.pop(0)
        return snapshot(self.app, ("Ok",) if not self.hands.ran else ("Ok", "Changed"))

    def _window_only(self) -> Snapshot:
        return snapshot(self.app, ("Ok",) if not self.hands.ran else ("Ok", "Changed"))

    def _read(self, cloud: bool) -> tuple[str, list[str]]:
        if self.on_read is not None:
            self.on_read()
        return "Page text: (test)", ["Title", "test page"]


def run_session(replies: list[str], *, watch: Watch | None = None, app: dict = APP,
                url: str | None = None, snapshots: list[Snapshot] | None = None,
                hands: Hands | None = None, brain: Brain | None = None,
                max_rounds: int = 6) -> tuple:
    reader = Reader()
    reader.front_app = app
    hands = hands or Hands()
    brain = brain or Brain(replies)
    session = ReplanSession(brain, hands, reader, watch=watch, app=app, url=url,
                          snapshots=snapshots, max_rounds=max_rounds)
    report = session.handle("do the thing", "en")
    return session, brain, hands, reader, report


def test_a_cloud_read_round_skips_the_settle_pump():
    session, brain, _, reader, report = run_session(["read", "done"])
    assert report.finished and reader.pumps == []
    assert session.snapshot_reads == 2 and len(brain.snaps) == 2


def test_a_cloud_look_round_skips_the_settle_pump():
    session, brain, _, reader, report = run_session(["look", "done"])
    assert report.finished and reader.pumps == []
    assert session.snapshot_reads == 2 and len(brain.snaps) == 2


def test_a_rejected_research_correction_skips_the_settle_pump():
    reader, brain = Reader(), Brain(['answer "no"', 'answer "no"'])
    session = ReplanSession(brain, Hands(), reader, max_rounds=2)
    report = session.handle(RESEARCH_REQUEST, "en")
    assert report.error and len(brain.snaps) == 2 and reader.pumps == []


def test_a_skipped_settle_still_reads_the_next_snapshot_fresh():
    first, second = snapshot(labels=("Save",)), snapshot(labels=("Delete",))
    third = snapshot(labels=("Delete", "Changed"))
    session, _, hands, reader, report = run_session(
        ["read", "press #1", "done"], snapshots=[first, second, third])
    assert report.finished and hands.labels == ["Delete"]
    assert session.snapshot_reads == 3 and 0 < sum(reader.pumps) <= 0.35


def test_a_skipped_settle_still_checks_stop_on_the_next_round():
    reader, brain = Reader(), Brain(["read", "done"])
    session = ReplanSession(brain, Hands(), reader)
    session.on_read = lambda: session.ex.stop.set()
    report = session.handle("do the thing", "en")
    assert report.stopped and len(brain.snaps) == 1 and reader.pumps == []


def test_a_skipped_settle_still_checks_privacy_on_the_next_round():
    reader, brain = Reader(), Brain(["read", "done"])
    session = ReplanSession(brain, Hands(), reader)
    session.urls = [None, "https://www.afip.gob.ar/account"]
    report = session.handle("do the thing", "en")
    assert report.finished and len(brain.snaps) == 2
    assert brain.snaps[1].elements == [] and reader.pumps == []


def test_a_same_app_action_with_a_quiet_watch_skips_the_fixed_wait():
    watch = Watch("quiet", sleeps=(0.08,))
    _, _, _, reader, report = run_session(["press #1", "done"], watch=watch)
    assert report.finished and reader.pumps == [0.08]
    assert watch.asked == [(11, 0.3, 0.08, 0.35)]


@pytest.mark.parametrize("kind", ["silent", "moving", "failed"])
def test_a_watch_without_reliable_evidence_settles_by_reading_the_screen(kind):
    watch = Watch("quiet" if kind == "failed" else kind, fail=kind == "failed")
    _, _, _, reader, report = run_session(["press #1", "done"], watch=watch)
    assert report.finished and 0 < sum(reader.pumps) <= 0.35
    assert watch.asked == [(11, 0.3, 0.08, 0.35)]


def test_a_watch_that_never_goes_quiet_only_waits_the_remaining_time():
    watch = Watch("moving", sleeps=(0.1, 0.1))
    _, _, _, reader, report = run_session(["press #1", "done"], watch=watch)
    assert report.finished and reader.pumps[:2] == [0.1, 0.1]
    assert len(reader.pumps) > 2 and sum(reader.pumps) <= 0.35


def test_a_read_after_an_unsettled_action_still_settles_once():
    watch = Watch("moving")
    _, _, _, reader, report = run_session(["press #1", "read", "done"], watch=watch)
    assert report.finished and reader.pumps[-1] == pytest.approx(0.35)


def test_a_read_after_a_quiet_action_skips_the_settle_pump():
    watch = Watch("quiet", sleeps=(0.08,))
    _, _, _, reader, report = run_session(["press #1", "read", "done"], watch=watch)
    assert report.finished and reader.pumps == [0.08]


def test_an_app_switch_settles_by_reading_the_screen_even_when_the_watch_is_quiet():
    watch = Watch("quiet")
    _, _, _, reader, report = run_session(['open_app "Notes"', "done"], watch=watch)
    assert report.finished and 0 < sum(reader.pumps) <= 0.35 and watch.asked == []


def test_a_browser_change_settles_by_reading_the_screen_even_when_the_watch_is_quiet():
    watch = Watch("quiet")
    _, _, _, reader, report = run_session(
        ["press #1", "done"], watch=watch, app=BROWSER_APP, url=PAGE_URL)
    assert report.finished and 0 < sum(reader.pumps) <= 0.35 and watch.asked == []


def test_a_research_note_type_that_needs_proof_keeps_the_fixed_wait():
    reader = Reader()
    reader.front_app = BROWSER_APP
    hands = Hands(reader)
    brain = Brain(["read", 'open_app "Notes"', f'type "{NOTE_TEXT}"'])
    browser = snapshot(BROWSER_APP, ("Bread instructions",))
    notes = notes_snapshot()
    session = ReplanSession(brain, hands, reader, watch=Watch("quiet"), app=BROWSER_APP, url=PAGE_URL,
                          snapshots=[browser, notes, notes, notes])
    report = session.handle(RESEARCH_REQUEST, "en")
    assert report.finished and hands.ran == ['open_app "Notes"', f'type "{NOTE_TEXT}"']
    assert reader.pumps == [pytest.approx(0.35), pytest.approx(0.35)]


def test_proof_typing_and_navigation_are_not_watch_shortcuts():
    watched = (Watch("quiet"), 11)
    proof_type, navigation = RoundState(), RoundState()
    proof_type.record_action(Action("type", text=NOTE_TEXT), watched, is_browser=False, requires_proof=True)
    navigation.record_action(Action("open_url", text=PAGE_URL), watched, is_browser=False,
                             requires_proof=False)
    assert not proof_type.can_wait_for_quiet and not navigation.can_wait_for_quiet


def test_a_local_round_settles_by_reading_the_screen():
    watch, reader, brain = Watch("quiet"), Reader(), Brain(["press #1", "done"])
    brain.cloud = False
    session = ReplanSession(brain, Hands(), reader, watch=watch)
    report = session.handle("do the thing", "en")
    assert report.finished and 0 < sum(reader.pumps) <= 0.35 and watch.asked == []


def test_the_settle_time_is_recorded_in_the_report():
    _, _, _, reader, report = run_session(["press #1", "done"])

    assert report.finished and report.settle_ms and sum(report.settle_ms) <= 0.35


def test_a_changed_screen_under_a_cloud_reply_never_runs_a_stale_id():
    first = snapshot(labels=("7", "8", "Sumar"))
    second = snapshot(labels=("Cerrar", "Guardar", "Cancelar"))
    watch = Watch("quiet")
    session, brain, hands, reader, report = run_session(
        ["press #1\npress #2\ndone", "done"], watch=watch, snapshots=[first, second, second])
    assert report.finished and hands.labels == ["7"] and len(brain.snaps) == 2
    assert brain.snaps[1].elements[0].label == "Cerrar"
