from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import host, pasteguard
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, STALE, Executor, Result
from runtime.safety import Risk, action_fingerprint


APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1}
TERMINAL = {"name": "Terminal", "bundle_id": "com.apple.Terminal", "pid": 2}


class FakeClipboard:
    def __init__(self, text: str = "hola", revision: int | None = 1) -> None:
        self.text = text
        self.revision = revision
        self.events: list[str] = []

    def get(self) -> str:
        self.events.append("get")
        return self.text

    def change_count(self) -> int | None:
        self.events.append("revision")
        return self.revision

    def bump(self) -> None:
        if self.revision is not None:
            self.revision += 1


class FakeGuards:
    def __init__(self, state: dict[str, bool]) -> None:
        self.state = state
        self.returns: list[bool] | None = None
        self.calls = 0

    def secure_input_active(self) -> bool:
        if self.returns is None:
            return self.state["secure"]

        answer = self.returns[min(self.calls, len(self.returns) - 1)]
        self.calls += 1
        return answer


class FakeHost:
    def __init__(self, clipboard: FakeClipboard, guards: FakeGuards) -> None:
        self.clipboard = clipboard
        self.guards = guards


class FakeAX:
    def __init__(self, element: Element, state: dict[str, bool]) -> None:
        self.element = element
        self.state = state
        self.activates_secure_on_focus = False

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        if handle != self.element.handle:
            return {}

        return {
            "AXRole": self.element.role,
            "AXTitle": self.element.label,
            "AXEnabled": True,
            "AXFocused": True,
        }

    def set_attr(self, handle: object, name: str, value: object) -> int:
        if name == "AXFocused" and self.activates_secure_on_focus:
            self.state["secure"] = True

        return 0


class FakeReader:
    def __init__(self, ax: FakeAX) -> None:
        self.ax = ax


class RecordingConfirmer:
    def __init__(self, clipboard: FakeClipboard, after: str = "") -> None:
        self.clipboard = clipboard
        self.after = after
        self.questions: list[Risk] = []

    def ask(self, question: str, risk: Risk, lang_code: str) -> bool:
        self.questions.append(risk)
        self.clipboard.events.append("ask")
        if self.after == "bump":
            self.clipboard.bump()
        elif self.after == "vanish":
            self.clipboard.revision = None

        return True


class PressingExecutor(Executor):
    def __init__(self, reader: FakeReader, confirmer: RecordingConfirmer) -> None:
        super().__init__(reader, confirmer)
        self.presses: list[str] = []

    def _point_at(self, el, snap=None) -> bool:
        return True

    def _press(self, combo: str) -> bool:
        self.presses.append(combo)
        return True


class VanishingExecutor(PressingExecutor):
    def __init__(self, reader: FakeReader, confirmer: RecordingConfirmer,
                 clipboard: FakeClipboard) -> None:
        super().__init__(reader, confirmer)
        self.clipboard = clipboard

    def _verify_input(self, element, snapshot, line: str) -> Result | None:
        self.clipboard.revision = None
        return super()._verify_input(element, snapshot, line)


def _field() -> Element:
    return Element(id=1, role="AXTextField", kind="textfield", label="Body", handle="field", focused=True)


def _reader(state: dict[str, bool], activate_on_focus: bool = False) -> FakeReader:
    ax = FakeAX(_field(), state)
    ax.activates_secure_on_focus = activate_on_focus
    return FakeReader(ax)


@pytest.fixture
def environment() -> Iterator[tuple[FakeClipboard, FakeGuards]]:
    clipboard = FakeClipboard()
    guards = FakeGuards({"secure": False})
    host.set_host(FakeHost(clipboard, guards))
    try:
        yield clipboard, guards
    finally:
        command_target.clear()
        host.set_host(None)


def _paste(clipboard: FakeClipboard, guards: FakeGuards, line: str, snapshot: Snapshot,
           after: str = "", activate_on_focus: bool = False) -> tuple[Result, PressingExecutor, RecordingConfirmer]:
    confirmer = RecordingConfirmer(clipboard, after)
    executor = PressingExecutor(_reader(guards.state, activate_on_focus=activate_on_focus), confirmer)
    result = executor.run(parse_line(line), snapshot, "en")
    return result, executor, confirmer


def _terminal_paste(clipboard: FakeClipboard, guards: FakeGuards,
                    after: str = "") -> tuple[Result, PressingExecutor, RecordingConfirmer]:
    snapshot = Snapshot(app=TERMINAL, elements=[_field()], binding=None)
    return _paste(clipboard, guards, "paste", snapshot, after=after)


def _late_focus_paste(environment: tuple[FakeClipboard, FakeGuards],
                      after: str = "") -> tuple[Result, PressingExecutor, RecordingConfirmer]:
    clipboard, guards = environment
    snapshot = Snapshot(app=APP, elements=[_field()], binding=None)
    return _paste(clipboard, guards, "paste #1", snapshot, after=after, activate_on_focus=True)


def test_a_risky_paste_whose_revision_changes_while_pending_is_not_pressed(environment) -> None:
    clipboard, guards = environment
    result, executor, _confirmer = _terminal_paste(clipboard, guards, after="bump")

    assert result.status == STALE
    assert result.detail == pasteguard.CHANGED
    assert executor.presses == []


def test_a_risky_paste_with_a_stable_revision_is_pressed(environment) -> None:
    clipboard, guards = environment
    result, executor, _confirmer = _terminal_paste(clipboard, guards)

    assert result.status == DONE
    assert executor.presses == ["cmd+v"]
    assert clipboard.events[:2] == ["revision", "ask"]
    assert clipboard.events.count("revision") >= 3


def test_a_risky_paste_rejects_a_missing_revision_before_asking(environment) -> None:
    clipboard, guards = environment
    clipboard.revision = None
    result, executor, confirmer = _terminal_paste(clipboard, guards)

    assert result.status == STALE
    assert result.detail == pasteguard.UNAVAILABLE
    assert confirmer.questions == []
    assert executor.presses == []


def test_a_risky_paste_refuses_a_revision_that_disappears_after_approval(environment) -> None:
    clipboard, guards = environment
    result, executor, _confirmer = _terminal_paste(clipboard, guards, after="vanish")

    assert result.status == STALE
    assert executor.presses == []


def test_a_risky_paste_refuses_an_unavailable_revision_before_the_shortcut(environment) -> None:
    clipboard, guards = environment
    confirmer = RecordingConfirmer(clipboard)
    executor = VanishingExecutor(_reader(guards.state), confirmer, clipboard)
    snapshot = Snapshot(app=TERMINAL, elements=[_field()], binding=None)

    result = executor.run(parse_line("paste"), snapshot, "en")

    assert result.status == STALE
    assert result.detail == pasteguard.CHANGED
    assert executor.presses == []


def test_a_late_focus_confirmation_binds_the_paste_to_the_clipboard_revision(environment) -> None:
    result, executor, _confirmer = _late_focus_paste(environment, after="bump")

    assert result.status == STALE
    assert executor.presses == []


def test_a_late_focus_confirmation_presses_when_the_revision_is_stable(environment) -> None:
    clipboard, _guards = environment
    result, executor, _confirmer = _late_focus_paste(environment)

    assert result.status == DONE
    assert executor.presses == ["cmd+v"]
    assert clipboard.events.index("revision") < clipboard.events.index("ask")


def test_a_late_focus_confirmation_rejects_a_missing_revision(environment) -> None:
    clipboard, _guards = environment
    clipboard.revision = None
    result, executor, confirmer = _late_focus_paste(environment)

    assert result.status == STALE
    assert result.detail == pasteguard.UNAVAILABLE
    assert confirmer.questions == []
    assert executor.presses == []


def test_a_late_secure_input_confirmation_binds_the_paste_to_the_revision(environment) -> None:
    clipboard, guards = environment
    guards.returns = [False, True]
    snapshot = Snapshot(app=APP, elements=[_field()], binding=None)
    result, executor, _confirmer = _paste(clipboard, guards, "paste", snapshot, after="bump")

    assert result.status == STALE
    assert executor.presses == []


def test_an_ordinary_paste_without_a_revision_still_presses_the_shortcut(environment) -> None:
    clipboard, guards = environment
    clipboard.revision = None
    snapshot = Snapshot(app=APP, elements=[_field()], binding=None)
    result, executor, _confirmer = _paste(clipboard, guards, "paste", snapshot)

    assert result.status == DONE
    assert executor.presses == ["cmd+v"]
    assert clipboard.events.count("revision") == 0


def test_the_action_fingerprint_changes_with_the_clipboard_revision() -> None:
    snapshot = Snapshot(app=TERMINAL, elements=[_field()], binding=None)
    risk = Risk("terminal", "paste")

    first = action_fingerprint(parse_line("paste"), snapshot, risk, clipboard_revision=1)
    second = action_fingerprint(parse_line("paste"), snapshot, risk, clipboard_revision=2)

    assert first != second
