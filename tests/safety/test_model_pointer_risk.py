import types

import pytest

from runtime import axtree, ground, pointrules, pointwords, vision
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, REFUSED, STALE, Executor, Result
from runtime.fast import BRAIN, Step
from runtime.live import LiveCommand
from runtime.safety import DenyAll, StopFlag


class FakeReader:
    def front(self):
        return {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1}

    def pump(self, seconds):
        pass


class RecordingExecutor:
    def __init__(self, status=DONE):
        self.stop = StopFlag()
        self.dry_run = False
        self.status = status
        self.ran = []

    def run(self, action, snap, lang, wait=True):
        self.ran.append(action.line())

        return Result(self.status, action.line(), risk="delete" if self.status == REFUSED else None)


class GuardedExecutor(Executor):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.dispatched = []

    def _do_point(self, action, element, snapshot, risk):
        self.dispatched.append((action.line(), risk.kind if risk else None))

        return Result(DONE, action.line(), "clicked on the point", risk=risk.kind if risk else None)


def base_snapshot(elements=(), app=None, **kwargs):
    return Snapshot(app=app or {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1},
                    window="Notes", elements=list(elements), **kwargs)


def icon_element(label="add the cheapest to the cart", frame=None, element_id=99):
    return Element(id=element_id, role="AXButton", kind="button", label=label,
                   frame=frame if frame is not None else [100.0, 50.0, 24.0, 24.0], seen=True)


def capture_and_point(monkeypatch, snapshot, element):
    calls = []

    def point_at(snap, reader, text, **kwargs):
        calls.append((snap, reader, text, kwargs))
        return element

    monkeypatch.setattr(axtree, "capture", lambda *args, **kwargs: snapshot)
    monkeypatch.setattr(vision, "point_at", point_at)

    return calls


def make_live(executor):
    live = LiveCommand.__new__(LiveCommand)
    live.session = types.SimpleNamespace(reader=FakeReader())
    live.ex = executor
    live.measurement = None
    live.refused = False
    live.halted = ""

    return live


def make_report():
    return types.SimpleNamespace(actions=[], refused=False, stopped=False)


def guarded_executor(reads):
    executor = GuardedExecutor(FakeReader(), DenyAll(), dry_run=True,
                               read_point=lambda reader, pid, x, y: next(reads))
    executor.dry_run = False

    return executor


def run_point(monkeypatch, snapshot, element, reads, text="add the cheapest to the cart", **step_kwargs):
    capture_and_point(monkeypatch, snapshot, element)
    executor = guarded_executor(iter(reads))
    live = make_live(executor)
    report = make_report()
    step = Step(0, "other", BRAIN, None, text, **step_kwargs)
    live._point(step, report, "en", 0.0)

    return live, executor, report


def test_a_model_point_presses_the_relative_centre_of_the_located_element(monkeypatch):
    snapshot = base_snapshot()
    element = icon_element(frame=[100.0, 50.0, 40.0, 20.0])
    capture_and_point(monkeypatch, snapshot, element)
    executor = RecordingExecutor()
    live = make_live(executor)
    report = make_report()

    live._point(Step(0, "other", BRAIN, None, "add the cheapest to the cart"), report, "en", 0.0)

    assert executor.ran == ["press #99 20 10"]
    assert report.actions[0]["detail"] == "pointed at on the screen"


def test_a_model_point_is_dispatched_after_its_live_label_is_read(monkeypatch):
    snapshot = base_snapshot()
    element = icon_element()
    reads = [pointwords.Under(words="Draft"), pointwords.Under(words="Draft")]

    live, executor, report = run_point(monkeypatch, snapshot, element, reads)

    assert executor.dispatched == [("press #99 12 12", None)]
    assert report.actions[0]["status"] == DONE and not report.refused


def test_a_risky_live_label_asks_before_dispatch(monkeypatch):
    snapshot = base_snapshot()
    element = icon_element()
    reads = [pointwords.Under(words="Delete")]

    live, executor, report = run_point(monkeypatch, snapshot, element, reads)

    assert executor.dispatched == []
    assert report.actions[0]["status"] == REFUSED and report.actions[0]["risk"] == "delete"
    assert report.refused and live.refused and live.halted == "the user said no"


@pytest.mark.parametrize("reading", [
    pointwords.Under(readable=False),
    pointwords.Under(words=""),
])
def test_an_unreadable_or_unnamed_model_point_asks_before_dispatch(monkeypatch, reading):
    snapshot = base_snapshot()
    element = icon_element()

    live, executor, report = run_point(monkeypatch, snapshot, element, [reading])

    assert executor.dispatched == []
    assert report.actions[0]["status"] == REFUSED and report.refused


def test_a_model_point_outside_the_window_is_not_dispatched(monkeypatch):
    snapshot = base_snapshot()
    element = icon_element()

    live, executor, report = run_point(monkeypatch, snapshot, element, [pointwords.Under(inside=False)])

    assert executor.dispatched == []
    assert report.actions[0]["status"] == FAILED


def test_a_risky_request_label_is_not_downgraded_by_a_safe_live_label(monkeypatch):
    snapshot = base_snapshot()
    element = icon_element(label="delete the note")
    reads = [pointwords.Under(words="Cancel")]

    live, executor, report = run_point(monkeypatch, snapshot, element, reads, text="delete the note")

    assert executor.dispatched == []
    assert report.actions[0]["status"] == REFUSED and report.actions[0]["risk"] == "delete"
    assert live.refused


def test_a_model_point_that_changes_before_dispatch_is_stale(monkeypatch):
    snapshot = base_snapshot()
    element = icon_element()
    reads = [pointwords.Under(words="Draft"), pointwords.Under(words="Delete")]

    live, executor, report = run_point(monkeypatch, snapshot, element, reads)

    assert executor.dispatched == []
    assert report.actions[0]["status"] == STALE


@pytest.mark.parametrize("frame", [
    None,
    [0.0, 0.0, 0.0, 24.0],
    [float("nan"), 0.0, 24.0, 24.0],
    [100.0, 50.0, 24.0],
])
def test_a_model_point_with_an_invalid_frame_is_not_dispatched(monkeypatch, frame):
    snapshot = base_snapshot()
    element = Element(id=99, role="AXButton", kind="button", label="add the cheapest to the cart",
                      frame=frame, seen=True)
    capture_and_point(monkeypatch, snapshot, element)
    executor = RecordingExecutor()
    live = make_live(executor)
    report = make_report()

    live._point(Step(0, "other", BRAIN, None, "add the cheapest to the cart"), report, "en", 0.0)

    assert executor.ran == [] and report.actions == []


def test_a_model_point_cannot_take_an_element_id_already_bound_in_the_snapshot(monkeypatch):
    existing = Element(id=99, role="AXButton", kind="button", label="Keep", frame=[0.0, 0.0, 10.0, 10.0])
    snapshot = base_snapshot([existing])
    element = icon_element()
    capture_and_point(monkeypatch, snapshot, element)
    executor = RecordingExecutor()
    live = make_live(executor)
    report = make_report()

    live._point(Step(0, "other", BRAIN, None, "add the cheapest to the cart"), report, "en", 0.0)

    assert executor.ran == [] and snapshot.get(99) is existing and report.actions == []


def test_a_model_point_is_not_looked_up_in_scope_or_in_private_places(monkeypatch):
    private = base_snapshot([], app={"name": "Mail", "bundle_id": "com.apple.mail", "pid": 1})
    scoped = base_snapshot(scope="sheet")
    secret = base_snapshot([Element(1, "AXTextField", "securefield", "Password", frame=[0.0, 0.0, 10.0, 10.0],
                                    secure=True)])

    for snapshot, step_kwargs in ((scoped, {}), (secret, {}), (base_snapshot(), {"is_private": True}),
                                  (private, {})):
        calls = capture_and_point(monkeypatch, snapshot, icon_element())
        executor = RecordingExecutor()
        live = make_live(executor)
        report = make_report()

        live._point(Step(0, "other", BRAIN, None, "add the cheapest to the cart", **step_kwargs),
                    report, "en", 0.0)

        assert calls == [] and executor.ran == [] and report.actions == []


def test_point_rules_keep_the_request_label_risk_when_the_live_label_is_safe():
    element = Element(id=1, role="AXButton", kind="button", label="delete the note",
                      frame=[0.0, 0.0, 24.0, 24.0], seen=True)
    snapshot = base_snapshot([element])

    judged = pointrules.judge(parse_line("press #1 12 12"), snapshot, element, None,
                              read=lambda *_: pointwords.Under(words="Cancel"))

    assert judged.risk is not None and judged.risk.kind == "delete"


def test_point_rules_judge_the_live_label_when_the_request_label_is_safe():
    element = Element(id=1, role="AXButton", kind="button", label="the icon",
                      frame=[0.0, 0.0, 24.0, 24.0], seen=True)
    snapshot = base_snapshot([element])

    judged = pointrules.judge(parse_line("press #1 12 12"), snapshot, element, None,
                              read=lambda *_: pointwords.Under(words="Delete"))

    assert judged.risk is not None and judged.risk.kind == "delete"


def test_point_rules_refuse_a_target_not_bound_to_the_snapshot():
    element = Element(id=1, role="AXButton", kind="button", label="the icon",
                      frame=[0.0, 0.0, 24.0, 24.0], seen=True)
    snapshot = base_snapshot()

    judged = pointrules.judge(parse_line("press #1 12 12"), snapshot, element, None,
                              read=lambda *_: pointwords.Under(words="Draft"))

    assert judged.failure == ground.explain("no_bounds", "en")
