from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import host, pasteguard
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, STALE, Executor, Result
from runtime.safety import Risk, classify


APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1}
TERMINAL = {"name": "Terminal", "bundle_id": "com.apple.Terminal", "pid": 2}


class FakeClipboard:
    def __init__(self, revision: int | None = 1) -> None:
        self.revision = revision
        self.events: list[str] = []

    def get(self) -> str:
        self.events.append("get")
        return "hola"

    def change_count(self) -> int | None:
        self.events.append("revision")
        return self.revision

    def bump(self) -> None:
        if self.revision is not None:
            self.revision += 1


class FakeGuards:
    def __init__(self, returns: list[bool]) -> None:
        self.returns = returns
        self.calls = 0

    def secure_input_active(self) -> bool:
        answer = self.returns[min(self.calls, len(self.returns) - 1)]
        self.calls += 1
        return answer


class FakeHost:
    def __init__(self, clipboard: FakeClipboard, guards: FakeGuards) -> None:
        self.clipboard = clipboard
        self.guards = guards


class FakeAX:
    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        return {}


class FakeReader:
    def __init__(self) -> None:
        self.ax = FakeAX()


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

        return True


class PressingExecutor(Executor):
    def __init__(self, confirmer: RecordingConfirmer) -> None:
        super().__init__(FakeReader(), confirmer)
        self.presses: list[str] = []

    def _press(self, combo: str) -> bool:
        self.presses.append(combo)
        return True


def _field() -> Element:
    return Element(id=1, role="AXTextField", kind="textfield", label="Password",
                   focused=True, secure=True)


def _plain_focused() -> Element:
    return Element(id=1, role="AXTextField", kind="textfield", label="Command", focused=True)


@pytest.fixture
def environment() -> Iterator[tuple[FakeClipboard, FakeGuards]]:
    clipboard = FakeClipboard()
    guards = FakeGuards([False])
    host.set_host(FakeHost(clipboard, guards))
    try:
        yield clipboard, guards
    finally:
        command_target.clear()
        host.set_host(None)


def _paste_key(clipboard: FakeClipboard, line: str, snapshot: Snapshot,
               after: str = "") -> tuple[Result, PressingExecutor, RecordingConfirmer]:
    confirmer = RecordingConfirmer(clipboard, after)
    executor = PressingExecutor(confirmer)
    result = executor.run(parse_line(line), snapshot, "en")

    return result, executor, confirmer


@pytest.mark.parametrize("line", ["key cmd+v", "key command+v", "key CMD + V"])
def test_direct_paste_key_aliases_need_terminal_confirmation(line: str) -> None:
    snapshot = Snapshot(app=TERMINAL, elements=[_plain_focused()], binding=None)

    risk = classify(parse_line(line), snapshot)

    assert risk is not None and risk.kind == "terminal"


def test_direct_paste_key_in_a_secure_field_asks_as_credentials_with_revision(environment) -> None:
    clipboard, _guards = environment
    snapshot = Snapshot(app=APP, elements=[_field()], binding=None)

    result, executor, confirmer = _paste_key(clipboard, "key cmd+v", snapshot, after="bump")

    assert result.status == STALE
    assert result.detail == pasteguard.CHANGED
    assert [risk.kind for risk in confirmer.questions] == ["credentials"]
    assert executor.presses == []


def test_direct_paste_key_in_a_secure_field_presses_when_the_revision_is_stable(environment) -> None:
    clipboard, _guards = environment
    snapshot = Snapshot(app=APP, elements=[_field()], binding=None)

    result, executor, confirmer = _paste_key(clipboard, "key cmd+v", snapshot)

    assert result.status == DONE
    assert [risk.kind for risk in confirmer.questions] == ["credentials"]
    assert executor.presses == ["cmd+v"]


def test_direct_paste_key_whose_revision_changes_while_pending_is_not_pressed(environment) -> None:
    clipboard, _guards = environment
    snapshot = Snapshot(app=TERMINAL, elements=[_plain_focused()], binding=None)

    result, executor, confirmer = _paste_key(clipboard, "key command+v", snapshot, after="bump")

    assert result.status == STALE
    assert result.detail == pasteguard.CHANGED
    assert [risk.kind for risk in confirmer.questions] == ["terminal"]
    assert executor.presses == []


def test_direct_paste_key_with_a_stable_revision_presses_the_original_combo(environment) -> None:
    clipboard, _guards = environment
    snapshot = Snapshot(app=TERMINAL, elements=[_plain_focused()], binding=None)

    result, executor, _confirmer = _paste_key(clipboard, "key command+v", snapshot)

    assert result.status == DONE
    assert executor.presses == ["command+v"]
    assert clipboard.events[:2] == ["revision", "ask"]
    assert clipboard.events.count("revision") >= 3


def test_direct_paste_key_rejects_a_missing_revision_before_asking(environment) -> None:
    clipboard, _guards = environment
    clipboard.revision = None
    snapshot = Snapshot(app=TERMINAL, elements=[_plain_focused()], binding=None)

    result, executor, confirmer = _paste_key(clipboard, "key cmd+v", snapshot)

    assert result.status == STALE
    assert result.detail == pasteguard.UNAVAILABLE
    assert confirmer.questions == []
    assert executor.presses == []


def test_direct_paste_key_with_secure_input_asks_for_credentials_and_checks_revision(environment) -> None:
    clipboard, _guards = environment
    snapshot = Snapshot(app=APP, elements=[_plain_focused()], binding=None)
    guards = FakeGuards([True])
    host.set_host(FakeHost(clipboard, guards))

    result, executor, confirmer = _paste_key(clipboard, "key cmd+v", snapshot, after="bump")

    assert result.status == STALE
    assert result.detail == pasteguard.CHANGED
    assert [risk.kind for risk in confirmer.questions] == ["credentials"]
    assert executor.presses == []


def test_late_secure_input_for_direct_paste_key_asks_with_the_clipboard_revision(environment) -> None:
    clipboard, _guards = environment
    snapshot = Snapshot(app=APP, elements=[_plain_focused()], binding=None)
    guards = FakeGuards([False, True])
    host.set_host(FakeHost(clipboard, guards))

    result, executor, confirmer = _paste_key(clipboard, "key cmd+v", snapshot, after="bump")

    assert result.status == STALE
    assert result.detail == pasteguard.CHANGED
    assert [risk.kind for risk in confirmer.questions] == ["credentials"]
    assert executor.presses == []


def test_an_ordinary_direct_paste_key_without_a_revision_still_presses(environment) -> None:
    clipboard, _guards = environment
    clipboard.revision = None
    snapshot = Snapshot(app=APP, elements=[_plain_focused()], binding=None)

    result, executor, confirmer = _paste_key(clipboard, "key cmd+v", snapshot)

    assert result.status == DONE
    assert executor.presses == ["cmd+v"]
    assert confirmer.questions == []
    assert clipboard.events.count("revision") == 0
