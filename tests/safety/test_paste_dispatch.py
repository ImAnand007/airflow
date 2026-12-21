from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from tests.support.clipboard_guard import ClipboardGuard
from tests.support.focus_fakes import MUSIC, FakeAX, FakeReader, Hands
from runtime import host, keys, preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, REFUSED, STALE, Executor, Result
from runtime.pasteguard import CHANGED, SECURE
from runtime.safety import Risk

MIRROR = {"name": "iPhone Mirroring", "bundle_id": "com.apple.ScreenContinuity", "pid": 71,
          "path": "/System/Applications/iPhone Mirroring.app"}


class FakeGuards:
    def __init__(self, state: dict[str, object]) -> None:
        self.state = state

    def secure_input_active(self) -> bool:
        error = self.state["error"]
        if error is not None:
            raise error

        return bool(self.state["secure"])


class FakeHost:
    def __init__(self, clipboard: ClipboardGuard, state: dict[str, object]) -> None:
        self.clipboard = clipboard
        self.guards = FakeGuards(state)


class Confirmer:
    def __init__(self) -> None:
        self.questions: list[Risk] = []

    def ask(self, question: str, risk: Risk, lang_code: str) -> bool:
        self.questions.append(risk)
        return True


class SideEffectAX(FakeAX):
    def __init__(self, after_bring_forward: Callable[[], None]) -> None:
        super().__init__()
        self.after_bring_forward = after_bring_forward

    def set_attr(self, handle: object, name: str, value: object) -> int:
        result = super().set_attr(handle, name, value)
        if name == "AXFrontmost" and handle == f"app{MIRROR['pid']}":
            self.after_bring_forward()

        return result


class PasteExecutor(Executor):
    def __init__(self, reader: FakeReader) -> None:
        super().__init__(reader, Confirmer())
        self._background_pointer = Hands()
        self.presses: list[str] = []

    def _press(self, combo: str) -> bool:
        self.presses.append(combo)
        return True


@pytest.fixture
def environment(tmp_path) -> Iterator[tuple[ClipboardGuard, dict[str, object]]]:
    clipboard = ClipboardGuard()
    clipboard.set("hola")
    state: dict[str, object] = {"secure": False, "error": None}
    host.set_host(FakeHost(clipboard, state))
    preferences.save(preferences.Preferences(background=True), path=tmp_path / "settings.json")
    try:
        yield clipboard, state
    finally:
        command_target.clear()
        preferences.reset()
        host.set_host(None)
        keys.acting_on(None)


def _reader(after_bring_forward: Callable[[], None]) -> FakeReader:
    reader = FakeReader(other=MUSIC)
    reader.by_pid[MIRROR["pid"]] = MIRROR
    reader.ax = SideEffectAX(after_bring_forward)
    reader.ax.front_pid = MIRROR["pid"]
    reader.ax.nodes[f"app{MIRROR['pid']}"] = {"AXFocusedWindow": "win", "AXMainWindow": "win"}
    reader.ax.nodes["win"] = {"AXRole": "AXWindow", "AXWindowNumber": 77}
    assert command_target.pin_window(reader) is not None
    reader.ax.front_pid = MUSIC["pid"]

    return reader


def _field(secure: bool = False, handle: object = None, focused: bool = False) -> Element:
    label = "Password" if secure else "Body"

    return Element(id=1, role="AXTextField", kind="textfield", label=label, handle=handle, secure=secure, focused=focused)


def _snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app=dict(MIRROR), elements=list(elements))


def _run(environment: tuple[ClipboardGuard, dict[str, object]], line: str, snapshot: Snapshot,
         after: Callable[[ClipboardGuard, dict[str, object]], None]) -> tuple[Result, PasteExecutor, Confirmer]:
    clipboard, state = environment
    reader = _reader(lambda: after(clipboard, state))
    target = next((element for element in snapshot.elements if element.handle is not None), None)
    if target is not None:
        reader.ax.nodes[target.handle] = {"AXRole": target.role, "AXTitle": target.label, "AXEnabled": True}
    executor = PasteExecutor(reader)

    return executor.run(parse_line(line), snapshot, "en"), executor, executor.confirmer


def _bump(clipboard: ClipboardGuard, state: dict[str, object]) -> None:
    clipboard.set("otro")


def _secure(clipboard: ClipboardGuard, state: dict[str, object]) -> None:
    state["secure"] = True


def _unreadable(clipboard: ClipboardGuard, state: dict[str, object]) -> None:
    state["error"] = OSError("no secure input probe")


@pytest.mark.parametrize("line", ["paste", "key cmd+v"])
def test_a_confirmed_paste_whose_revision_changes_during_bring_forward_is_not_pressed(environment, line) -> None:
    result, executor, confirmer = _run(environment, line, _snapshot(_field(secure=True, focused=True)), _bump)

    assert (result.status, result.detail) == (STALE, CHANGED)
    assert [risk.kind for risk in confirmer.questions] == ["credentials"]
    assert executor.presses == []


@pytest.mark.parametrize("line", ["paste", "key cmd+v"])
def test_a_paste_refuses_secure_input_that_switches_on_during_bring_forward(environment, line) -> None:
    result, executor, confirmer = _run(environment, line, _snapshot(_field(focused=True)), _secure)

    assert (result.status, result.detail, result.risk) == (REFUSED, SECURE, "credentials")
    assert confirmer.questions == []
    assert executor.presses == []


def test_a_credentials_bound_paste_allows_secure_input_that_switches_on_during_bring_forward(environment) -> None:
    result, executor, confirmer = _run(environment, "paste", _snapshot(_field(secure=True, focused=True)), _secure)

    assert result.status == DONE
    assert [risk.kind for risk in confirmer.questions] == ["credentials"]
    assert executor.presses == ["cmd+v"]


def test_a_paste_refuses_when_secure_input_cannot_be_read_during_bring_forward(environment) -> None:
    result, executor, _confirmer = _run(environment, "key cmd+v", _snapshot(_field(focused=True)), _unreadable)

    assert (result.status, result.detail, result.risk) == (REFUSED, SECURE, "credentials")
    assert executor.presses == []


def test_a_targeted_paste_whose_revision_changes_during_bring_forward_is_not_pressed(environment) -> None:
    result, executor, confirmer = _run(environment, "paste #1", _snapshot(_field(secure=True, handle="field")), _bump)

    assert (result.status, result.detail) == (STALE, CHANGED)
    assert [risk.kind for risk in confirmer.questions] == ["credentials"]
    assert executor.presses == []


def test_a_targeted_paste_refuses_secure_input_that_switches_on_during_bring_forward(environment) -> None:
    result, executor, confirmer = _run(environment, "paste #1", _snapshot(_field(handle="field")), _secure)

    assert (result.status, result.detail, result.risk) == (REFUSED, SECURE, "credentials")
    assert confirmer.questions == []
    assert executor.presses == []
