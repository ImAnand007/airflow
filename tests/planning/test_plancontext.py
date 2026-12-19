import types

import pytest

from runtime import axtree, localdraft, plancontext
from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.live import LiveCommand
from runtime.session import Report

from tests.commands.test_live import FakeExecutor, FakeRouter, FakeSession

APP = {"bundle_id": "com.apple.Notes", "name": "Notes", "pid": 1}
OTHER_APP = {"bundle_id": "com.apple.Safari", "name": "Safari", "pid": 2}
WINDOW = object()
OTHER_WINDOW = object()
PAGE = object()


class Accessibility:
    def __init__(self, window: object | None = WINDOW, page: object | None = PAGE,
                 url: str = "https://example.org/", number: int = 7) -> None:
        self.window, self.page, self.url, self.number = window, page, url, number

    def app_element(self, pid: int) -> object:
        return ("app", pid)

    def attr_raw(self, handle: object, name: str) -> object:
        if isinstance(handle, tuple) and handle[0] == "app" and name in ("AXFocusedWindow", "AXMainWindow"):
            return self.window
        if handle == self.window and name == "AXChildren":
            return [self.page] if self.page is not None else []
        return None

    def attr(self, handle: object, name: str) -> object:
        if handle == self.window and name == "AXWindowNumber":
            return self.number
        if handle == self.page and name == "AXURL":
            return self.url
        return None


class Reader:
    def __init__(self, accessibility: Accessibility | None = None, front: dict | None = APP,
                 actual: dict | None = OTHER_APP) -> None:
        self.ax = accessibility if accessibility is not None else Accessibility()
        self._front = front
        self._actual = actual

    def front(self) -> dict | None:
        if self._front is None:
            return None
        return dict(self._front)

    def actual_front(self) -> dict | None:
        if self._actual is None:
            return None
        return dict(self._actual)


class WatchOnlyReader:
    def __init__(self, front: dict | None = APP) -> None:
        self._front = front

    def front(self) -> dict | None:
        if self._front is None:
            return None
        return dict(self._front)


class Watch:
    def __init__(self, pid: int | None = 1, changed: bool = False, reported: bool = True,
                 alive: bool = True) -> None:
        self.pid, self.changed, self.reported, self.alive = pid, changed, reported, alive

    def changed_since(self, mark: int) -> bool:
        return self.changed

    def has_reported(self, mark: int) -> bool:
        return self.alive and self.reported and mark > 0


class Cloud:
    def __init__(self) -> None:
        self.given: dict | None = None
        self.brain = object()

    def handle(self, text: str, lang: str, t0: float | None = None, **given: object) -> Report:
        self.given = given
        return Report(lang=lang, transcript=text)


def binding(window: object | None = WINDOW, page: object | None = PAGE,
            url: str = "https://example.org/") -> Binding:
    return Binding(window, (0,) if page is not None else (), page, url)


def snapshot(bound: Binding | None = None, app: dict | None = None) -> Snapshot:
    return Snapshot(app=dict(APP if app is None else app), window="Notes", binding=bound, elements=[])


def pre_read(watch: localdraft.Watch | None = None, actions: int = 2, pid: int = 1,
             window: object | None = WINDOW, number: int | None = 7) -> localdraft.PreRead:
    current = Watch() if watch is None else watch
    return localdraft.PreRead(current, 1, actions, pid, window, number)


def command(reader: Reader | WatchOnlyReader | None) -> LiveCommand:
    session = FakeSession()
    lc = LiveCommand(session, FakeExecutor(), router=FakeRouter({}), log=lambda *_: None, decide=lambda note: None)
    session.reader = reader
    return lc


def test_a_bound_snapshot_stands_when_the_same_accessible_app_and_window_are_in_front() -> None:
    assert plancontext.snapshot_is_current(snapshot(binding()), Reader())


def test_a_bound_snapshot_does_not_stand_when_accessibility_reports_another_window_with_the_same_title() -> None:
    reader = Reader(Accessibility(window=OTHER_WINDOW))

    assert not plancontext.snapshot_is_current(snapshot(binding()), reader)


def test_a_bound_snapshot_does_not_stand_when_the_document_changed() -> None:
    reader = Reader(Accessibility(url="https://example.org/other"))

    assert not plancontext.snapshot_is_current(snapshot(binding()), reader)


def test_a_bound_snapshot_does_not_stand_when_another_app_is_in_front() -> None:
    assert not plancontext.snapshot_is_current(snapshot(binding()), Reader(front=OTHER_APP))


@pytest.mark.parametrize(
    "snap, reader",
    [
        (snapshot(binding(), app={"name": "Notes"}), Reader()),
        (snapshot(Binding(None)), Reader(Accessibility(window=None, page=None))),
        (snapshot(None), Reader()),
        (snapshot(binding()), WatchOnlyReader()),
        (snapshot(binding()), Reader(front=None)),
        (snapshot(binding()), None),
    ],
)
def test_a_bound_snapshot_does_not_stand_without_verifiable_app_window_or_access(
    snap: Snapshot, reader: object
) -> None:
    assert not plancontext.snapshot_is_current(snap, reader)


def test_a_pinned_background_target_stands_when_the_user_is_in_another_app() -> None:
    reader = Reader(front=APP, actual=OTHER_APP)

    assert plancontext.snapshot_is_current(snapshot(binding()), reader)
    assert plancontext.read_is_current(snapshot(binding()), pre_read(), reader, 2)


def test_a_pre_read_stands_with_a_matching_binding_watch_and_action_count() -> None:
    assert plancontext.read_is_current(snapshot(binding()), pre_read(), Reader(), 2)


@pytest.mark.parametrize(
    "snap, read, reader, actions_now",
    [
        (snapshot(binding()), None, Reader(), 0),
        (snapshot(None), pre_read(), Reader(), 2),
        (snapshot(None), pre_read(), WatchOnlyReader(), 2),
        (snapshot(binding()), pre_read(), WatchOnlyReader(), 2),
        (snapshot(binding()), pre_read(), None, 2),
        (snapshot(binding()), pre_read(pid=0), Reader(), 2),
        (snapshot(binding()), pre_read(window=None), Reader(Accessibility(window=None, page=None)), 2),
        (snapshot(binding(), app=OTHER_APP), pre_read(), Reader(), 2),
        (snapshot(binding(OTHER_WINDOW)), pre_read(), Reader(Accessibility(window=WINDOW)), 2),
        (snapshot(binding()), pre_read(Watch(changed=True)), Reader(), 2),
        (snapshot(binding()), pre_read(Watch(reported=False)), Reader(), 2),
        (snapshot(binding()), pre_read(Watch(alive=False)), Reader(), 2),
        (snapshot(binding()), pre_read(Watch(pid=None)), Reader(), 2),
        (snapshot(binding()), pre_read(Watch(pid=OTHER_APP["pid"])), Reader(), 2),
        (snapshot(binding()), pre_read(), Reader(), 3),
        (snapshot(binding()), localdraft.PreRead(None, 1, 2, 1, WINDOW, 7), Reader(), 2),
    ],
)
def test_a_pre_read_does_not_stand_without_verified_watch_binding_or_reader(
    snap: Snapshot, read: localdraft.PreRead | None, reader: object, actions_now: int
) -> None:
    assert not plancontext.read_is_current(snap, read, reader, actions_now)


def test_a_seen_snapshot_stands_while_its_watch_and_bound_window_match() -> None:
    seen = (snapshot(binding()), (Watch(), 4))

    assert plancontext.seen_is_current(seen, Reader())


@pytest.mark.parametrize(
    "seen, reader",
    [
        (None, Reader()),
        ("not-a-tuple", Reader()),
        ((snapshot(binding()),), Reader()),
        ((snapshot(binding()), ()), Reader()),
        ((snapshot(binding()), (None, 4)), Reader()),
        ((snapshot(binding()), (Watch(), None)), Reader()),
        ((snapshot(binding()), (Watch(changed=True), 4)), Reader()),
        ((snapshot(binding()), (Watch(pid=None), 4)), Reader()),
        ((snapshot(binding()), (Watch(pid=OTHER_APP["pid"]), 4)), Reader()),
        ((snapshot(binding()), (Watch(alive=False), 4)), Reader()),
        ((snapshot(binding()), (Watch(reported=False), 4)), Reader()),
        ((snapshot(binding()), (Watch(), 4)), Reader(front=OTHER_APP)),
        ((snapshot(binding(OTHER_WINDOW)), (Watch(), 4)), Reader()),
        ((snapshot(binding(), app={"name": "Notes"}), (Watch(), 4)), Reader()),
        ((snapshot(None), (Watch(), 4)), Reader()),
        ((snapshot(None), (Watch(), 4)), WatchOnlyReader()),
        ((snapshot(binding()), (Watch(), 4)), WatchOnlyReader()),
        ((snapshot(binding()), (Watch(), 4)), None),
    ],
)
def test_a_seen_read_does_not_stand_without_verified_watch_binding_or_reader(
    seen: object, reader: object
) -> None:
    assert not plancontext.seen_is_current(seen, reader)


@pytest.mark.parametrize("case", ["no_pre_read", "no_binding", "other_window"])
def test_the_live_pre_read_check_fails_closed_when_verification_is_missing(case: str) -> None:
    reader = Reader(Accessibility(window=WINDOW))
    lc = command(reader)
    try:
        lc.pre_snap = snapshot(binding() if case != "no_binding" else None)
        lc.pre_read = None if case == "no_pre_read" else pre_read(actions=axtree.actions_count())
        if case == "other_window":
            lc.pre_snap = snapshot(binding(OTHER_WINDOW))
        lc.pre_heard = ((Watch(), 1), axtree.actions_count())

        assert not lc._is_pre_read_current()
    finally:
        lc.close()


def test_the_live_pre_read_check_accepts_the_same_bound_window_with_a_calm_watch() -> None:
    reader = Reader(Accessibility(window=WINDOW))
    lc = command(reader)
    try:
        lc.pre_snap = snapshot(binding())
        lc.pre_heard = ((Watch(), 1), axtree.actions_count())
        lc.pre_read = pre_read(actions=axtree.actions_count())

        assert lc._is_pre_read_current()
    finally:
        lc.close()


def test_the_live_pre_read_usable_requires_a_verified_bound_pre_read() -> None:
    reader = Reader(Accessibility(window=WINDOW))
    lc = command(reader)
    try:
        lc.pre_snap = snapshot(binding())
        lc.pre_read = pre_read(actions=axtree.actions_count())
        assert lc._pre_read_usable()

        lc.pre_snap = snapshot(None)
        assert not lc._pre_read_usable()

        lc.pre_snap = snapshot(binding())
        lc.pre_read = None
        assert not lc._pre_read_usable()
    finally:
        lc.close()


def test_the_cloud_planner_reuses_a_seen_read_only_for_the_same_bound_window() -> None:
    lc = command(Reader(Accessibility(window=WINDOW)))
    try:
        lc.cloud, lc.plans = Cloud(), None
        step = types.SimpleNamespace(text="x", intent="other", index=0)
        local = Report(lang="en", transcript="x")
        local.actions = []
        changed = snapshot(binding(OTHER_WINDOW))
        local.seen = (changed, (Watch(), 4))
        lc._escalate(step, local, "en", 0.0, [], ())
        assert "first_snap" not in lc.cloud.given

        unbound = snapshot(None)
        local.seen = (unbound, (Watch(), 4))
        lc._escalate(step, local, "en", 0.0, [], ())
        assert "first_snap" not in lc.cloud.given

        same = snapshot(binding())
        local.seen = (same, (Watch(), 4))
        lc._escalate(step, local, "en", 0.0, [], ())
        assert lc.cloud.given["first_snap"] is same
    finally:
        lc.close()
