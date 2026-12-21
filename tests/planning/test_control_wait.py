from __future__ import annotations

import pytest

from runtime.actions import Action
from runtime.binding import Binding
from runtime.effects import Effect
from runtime.replanwait import ReplanWait, RoundState
from runtime.snapshot import Element, Snapshot
from tests.support.settling import APP, Brain, Hands, Reader, ReplanSession, Watch, snapshot


class ToggleReader(Reader):
    def __init__(self, values: tuple[object, ...] = (1, 1)) -> None:
        super().__init__()
        self.values = list(values)
        self.window = "window"
        self.fields: dict[str, object] = {"AXWindow": self.window, "AXTitle": "X",
                                          "AXRole": "AXCheckBox", "AXEnabled": True}
        self.owner = APP["pid"]

    def app_element(self, pid: int) -> str:
        assert pid == APP["pid"]
        return "application"

    def attr_raw(self, handle: str, name: str) -> object:
        assert (handle, name) == ("application", "AXFocusedWindow")
        return self.window

    def pid_of(self, handle: str) -> int:
        assert handle == "target"
        return self.owner

    def attrs(self, handle: str, names: list[str]) -> dict[str, object]:
        assert handle == "target"
        value = self.values.pop(0)
        if isinstance(value, Exception):
            raise value
        return {"AXValue": value, **self.fields}


def toggle(selected: bool, role: str = "AXCheckBox", kind: str = "checkbox") -> Snapshot:
    control = Element(1, role, kind, "X", handle="target", selected=selected)
    return Snapshot(dict(APP), "Window", [control], binding=Binding("window"))


def run_toggle(reader: ToggleReader, before: Snapshot, after: Snapshot) -> ReplanSession:
    brain = Brain(["press #1", "done"])
    hands = Hands()
    session = ReplanSession(brain, hands, reader, snapshots=[before, after])
    report = session.handle("do the thing", "en")
    assert report.finished and hands.ran == ["press #1"]
    assert brain.snaps[-1] is after and session.snapshot_reads == 2
    return session


@pytest.mark.parametrize("role, kind", [("AXCheckBox", "checkbox"), ("AXToggle", "switch"),
                                         ("AXSwitch", "switch"), ("AXRadioButton", "radio")])
def test_stable_selection_only_shortens_wait_before_a_full_read(role: str, kind: str) -> None:
    reader = ToggleReader()
    reader.fields["AXRole"] = role
    run_toggle(reader, toggle(False, role, kind), toggle(True, role, kind))
    assert reader.pumps == [0.08, 0.08] and not reader.values


def test_unchecking_requires_two_explicit_zeroes() -> None:
    reader = ToggleReader((0, "0"))
    run_toggle(reader, toggle(True), toggle(False))
    assert reader.pumps == [0.08, 0.08]


@pytest.mark.parametrize("value", [None, "", "unknown", 2, 1, RuntimeError("lost")])
def test_unreadable_or_unstable_state_keeps_the_wait(value: object) -> None:
    reader = ToggleReader((0, value))
    run_toggle(reader, toggle(True), toggle(False))
    assert sum(reader.pumps) == pytest.approx(0.35)


@pytest.mark.parametrize("field, value", [("AXEnabled", False), ("AXWindow", "other"), ("AXTitle", "Y"),
                                           ("AXRole", "AXButton"), ("AXWindow", None), ("AXEnabled", None)])
def test_an_unusable_or_changed_target_keeps_the_wait(field: str, value: object) -> None:
    reader = ToggleReader()
    reader.fields[field] = value
    run_toggle(reader, toggle(False), toggle(True))
    assert sum(reader.pumps) == pytest.approx(0.35)


@pytest.mark.parametrize("change", ["owner", "window", "front"])
def test_a_different_window_or_process_keeps_the_wait(change: str) -> None:
    reader = ToggleReader()
    if change == "owner":
        reader.owner += 1
    elif change == "window":
        reader.window = "other"
    else:
        reader.front_app = dict(APP, pid=17)
    run_toggle(reader, toggle(False), toggle(True))
    assert sum(reader.pumps) == pytest.approx(0.35)


@pytest.mark.parametrize("change", ["web", "dialog", "unbound", "page", "secure", "offscreen", "seen", "disabled",
                                    "button", "chain", "browser"])
def test_uncertain_actions_do_not_probe_the_control(change: str) -> None:
    reader, state = ToggleReader(), RoundState()
    snapshot = toggle(False)
    element = snapshot.elements[0]
    element.in_web = change == "web"
    element.secure = change == "secure"
    element.offscreen = change == "offscreen"
    element.seen = change == "seen"
    element.enabled = change != "disabled"
    if change == "dialog":
        snapshot.dialog = "sheet"
    elif change == "unbound":
        snapshot.binding = None
    elif change == "page":
        snapshot.binding = Binding("window", page="web")
    elif change == "button":
        element.kind, element.role = "button", "AXButton"

    for _ in range(2 if change == "chain" else 1):
        state.record_action(Action("press", target=1), None, is_browser=change == "browser",
                            snapshot=snapshot)

    ReplanWait(0.35, {}).finish_round(reader, state, cloud=True, stopped=lambda: False)
    assert reader.pumps == [0.35] and reader.values == [1, 1]


def test_stop_during_the_first_pause_prevents_another_read() -> None:
    reader, state = ToggleReader(), RoundState()
    state.record_action(Action("press", target=1), None, is_browser=False,
                        snapshot=toggle(False))
    ReplanWait(0.35, {}).finish_round(reader, state, cloud=True,
                                     stopped=lambda: bool(reader.pumps))
    assert reader.pumps == [0.08] and reader.values == [1, 1]


def test_a_shortened_selection_readback_reports_the_time_it_really_waited() -> None:
    reader, state = ToggleReader(), RoundState()
    state.record_action(Action("press", target=1), None, is_browser=False,
                        snapshot=toggle(False))

    spent = ReplanWait(0.35, {}, clock=lambda: reader.seconds).finish_round(
        reader, state, cloud=True, stopped=lambda: False)

    assert reader.pumps == [0.08, 0.08] and spent == pytest.approx(sum(reader.pumps))


def test_a_verified_toggle_change_does_not_run_the_selection_wait() -> None:
    reader, hands = ToggleReader(), Hands(effect=Effect.VERIFIED)
    session = ReplanSession(Brain(["press #1", "done"]), hands, reader,
                            snapshots=[toggle(False), toggle(True)])
    report = session.handle("do the thing", "en")

    assert report.finished and hands.ran == ["press #1"] and session.snapshot_reads == 2
    assert reader.pumps == [] and reader.values == [1, 1]


def test_a_quiet_watch_that_bypasses_sleep_reports_the_clock_time_it_spent() -> None:
    reader, state = Reader(), RoundState()
    watch = Watch("quiet", cost=0.03, clock=reader.advance)
    state.record_action(Action("press", target=1), (watch, 11), is_browser=False, snapshot=snapshot())

    spent = ReplanWait(0.35, {}, clock=lambda: reader.seconds).finish_round(
        reader, state, cloud=True, stopped=lambda: False)

    assert spent == pytest.approx(0.03) and reader.pumps == []


class OverrunReader(Reader):
    def __init__(self, extra: float) -> None:
        super().__init__()
        self.extra = extra

    def pump(self, seconds: float) -> None:
        super().pump(seconds)
        self.seconds += self.extra
        self.extra = 0.0


def test_an_overrunning_event_pump_is_subtracted_from_the_settle_budget() -> None:
    reader, state = OverrunReader(extra=0.15), RoundState()
    watch = Watch("moving", sleeps=(0.05,))
    state.record_action(Action("press", target=1), (watch, 11), is_browser=False, snapshot=snapshot())

    spent = ReplanWait(0.35, {}, clock=lambda: reader.seconds).finish_round(
        reader, state, cloud=True, stopped=lambda: False, read_window=snapshot)

    assert reader.seconds == pytest.approx(0.35) and spent == pytest.approx(0.35)


@pytest.mark.parametrize("ran", [False, True])
def test_pump_overrun_is_part_of_the_report_without_a_signature(ran: bool) -> None:
    reader, state = OverrunReader(extra=0.15), RoundState()
    state.host_action_ran = ran
    spent = ReplanWait(0.35, {}, clock=lambda: reader.seconds).finish_round(reader, state, cloud=True)

    assert spent == pytest.approx(0.50)
