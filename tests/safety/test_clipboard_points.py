from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import copyguard, host, pasteguard, pointclipboard, pointrules, pointwords
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, STALE, Executor, Result
from runtime.safety import AllowAll, Risk
from tests.support.clipboard_guard import ClipboardGuard

APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1, "path": "/Applications/Notes.app"}
TERMINAL = {"name": "Terminal", "bundle_id": "com.apple.Terminal", "pid": 2,
            "path": "/System/Applications/Utilities/Terminal.app"}
FRAME = [0.0, 0.0, 400.0, 300.0]


class FakeGuards:
    def __init__(self) -> None:
        self.secure = False

    def secure_input_active(self) -> bool:
        return self.secure


class FakeHost:
    def __init__(self, clipboard: ClipboardGuard) -> None:
        self.clipboard = clipboard
        self.guards = FakeGuards()


class FakeAX:
    def __init__(self, node: dict[str, object]) -> None:
        self.node = node

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        return {name: self.node[name] for name in names if name in self.node}


class FakeReader:
    def __init__(self, node: dict[str, object] | None = None, app: dict[str, object] | None = None) -> None:
        self.ax = FakeAX(node or {})
        self.app = dict(app or APP)

    def front(self) -> dict[str, object]:
        return dict(self.app)


class Confirmer:
    def __init__(self, clipboard: ClipboardGuard | None = None) -> None:
        self.clipboard = clipboard
        self.questions: list[Risk] = []

    def ask(self, question: str, risk: Risk, lang_code: str) -> bool:
        self.questions.append(risk)
        if self.clipboard is not None:
            self.clipboard.set("otro")

        return True


class RecordingExecutor(Executor):
    def __init__(self, reader: FakeReader, confirmer: Confirmer | None = None,
                 read_point: pointrules.ReadPoint | None = None) -> None:
        super().__init__(reader, confirmer or AllowAll(), read_point=read_point)
        self.points: list[str] = []
        self.presses: list[str] = []

    def _do_point(self, action, element, snapshot, risk) -> Result:
        self.points.append(action.line())
        return Result(DONE, action.line(), risk=risk.kind if risk else None)

    def _do_press(self, action, element, snapshot, risk) -> Result:
        self.presses.append(action.line())
        if action.start is not None:
            return super()._do_press(action, element, snapshot, risk)
        return Result(DONE, action.line(), risk=risk.kind if risk else None)


@pytest.fixture
def environment() -> Iterator[tuple[ClipboardGuard, FakeHost]]:
    clipboard = ClipboardGuard()
    clipboard.set("hola")
    fake_host = FakeHost(clipboard)
    host.set_host(fake_host)
    try:
        yield clipboard, fake_host
    finally:
        command_target.clear()
        host.set_host(None)


def canvas() -> Element:
    return Element(1, "AXImage", "canvas", "drawing surface 400 wide 300 high", frame=FRAME, seen=True)


def screen(*elements: Element, app: dict[str, object] = APP) -> Snapshot:
    return Snapshot(app=dict(app), elements=[canvas(), *elements])


def judge(line: str, reading: pointwords.Under, *elements: Element) -> pointrules.Judged:
    snapshot = screen(*elements)
    return pointrules.judge(parse_line(line), snapshot, snapshot.get(1), None, read=lambda *_: reading)


@pytest.mark.parametrize("line", ["press #1 200 150", "open #1 200 150"])
@pytest.mark.parametrize("words", [
    "Copy", "Cut", "Edit > Copy", "Copiar", "Cortar",
    "Paste", "Edit > Paste", "Pegar", "Paste and Match Style",
    "cmd+c", "command+x", "cmd+v", "command+v",
])
def test_a_coordinate_press_or_open_on_a_clipboard_control_is_rejected(line: str, words: str) -> None:
    judged = judge(line, pointwords.Under(words=words))

    assert judged.failure == pointclipboard.REFUSAL
    assert judged.risk is None


@pytest.mark.parametrize("reading", [
    pointwords.Under(name="Copy"),
    pointwords.Under(words="Draft", name="Paste"),
    pointwords.Under(words="Draft", name="Copiar"),
])
def test_ax_name_evidence_at_a_point_is_judged_for_clipboard_controls(reading: pointwords.Under) -> None:
    judged = judge("press #1 200 150", reading)

    assert judged.failure == pointclipboard.REFUSAL


@pytest.mark.parametrize("element", [
    Element(2, "AXButton", "button", "Paste", frame=[180.0, 130.0, 40.0, 40.0]),
    Element(2, "AXMenuItem", "menuitem", "Duplicate", shortcut="command+c", frame=[180.0, 130.0, 40.0, 40.0]),
    Element(2, "AXMenuItem", "menu", "Duplicate", shortcut="cmd+v", frame=[180.0, 130.0, 40.0, 40.0]),
])
def test_ax_anchor_evidence_at_a_point_is_judged_for_clipboard_controls(element: Element) -> None:
    judged = judge("press #1 200 150", pointwords.Under(words="Draft"), element)

    assert judged.failure == pointclipboard.REFUSAL


def test_a_coordinate_press_on_a_clipboard_control_target_is_rejected() -> None:
    target = Element(1, "AXMenuItem", "menu", "Paste", frame=[0.0, 0.0, 40.0, 40.0])
    snapshot = Snapshot(app=dict(APP), elements=[target])

    judged = pointrules.judge(parse_line("press #1 20 20"), snapshot, target, None,
                              read=lambda *_: pointwords.Under(words="Draft"))

    assert judged.failure == pointclipboard.REFUSAL


@pytest.mark.parametrize("words", ["Draft", "Copy link", "Paste link", "Copiar enlace", "Recortar"])
def test_benign_words_at_a_point_keep_their_existing_semantics(words: str) -> None:
    judged = judge("press #1 200 150", pointwords.Under(words=words))

    assert judged.failure == "" and judged.risk is None


def test_a_menu_on_clipboard_words_is_still_a_menu() -> None:
    judged = judge("menu #1 200 150", pointwords.Under(words="Paste"))

    assert judged.failure == "" and judged.risk is None


@pytest.mark.parametrize("line", ["drag #1 200 150 200 150", "drag #1 200 150 250 150"])
def test_a_drag_on_clipboard_words_keeps_its_existing_semantics(line: str) -> None:
    judged = judge(line, pointwords.Under(words="Paste"))

    assert judged.failure == "" and judged.risk is None


@pytest.mark.parametrize("line", ["press #1 200 150", "open #1 200 150"])
def test_the_executor_does_not_dispatch_a_coordinate_clipboard_control(
        environment: tuple[ClipboardGuard, FakeHost], line: str) -> None:
    executor = RecordingExecutor(FakeReader(), read_point=lambda *_: pointwords.Under(words="Paste"))

    result = executor.run(parse_line(line), screen(), "en")

    assert (result.status, result.detail) == (FAILED, pointclipboard.REFUSAL)
    assert executor.points == []
    assert executor.presses == []


@pytest.mark.parametrize("line", ["press #1 200 150", "open #1 200 150"])
def test_the_executor_still_dispatches_a_safe_coordinate_press_or_open(
        environment: tuple[ClipboardGuard, FakeHost], line: str) -> None:
    executor = RecordingExecutor(FakeReader(), read_point=lambda *_: pointwords.Under(words="Draft"))

    result = executor.run(parse_line(line), screen(), "en")

    assert result.status == DONE and executor.points == [line]


def test_a_point_that_becomes_a_clipboard_control_before_dispatch_is_stale(
        environment: tuple[ClipboardGuard, FakeHost]) -> None:
    readings = iter([pointwords.Under(words="Draft"), pointwords.Under(words="Copy")])
    executor = RecordingExecutor(FakeReader(), read_point=lambda *_: next(readings))

    result = executor.run(parse_line("press #1 200 150"), screen(), "en")

    assert (result.status, result.detail) == (STALE, pointclipboard.REFUSAL)
    assert executor.points == []
    assert executor.presses == []


def test_a_direct_accessible_copy_control_keeps_its_guard(environment: tuple[ClipboardGuard, FakeHost]) -> None:
    _clipboard, fake_host = environment
    fake_host.guards.secure = True
    target = Element(2, "AXButton", "button", "Copy", handle="copy")
    node = {"AXRole": "AXButton", "AXTitle": "Copy", "AXEnabled": True}
    executor = RecordingExecutor(FakeReader(node))

    result = executor.run(parse_line("press #2"), Snapshot(app=dict(APP), elements=[target]), "en")

    assert (result.status, result.detail) == (FAILED, copyguard.COPY_REFUSAL)
    assert executor.presses == []


def test_a_direct_accessible_paste_control_keeps_revalidation(
        environment: tuple[ClipboardGuard, FakeHost]) -> None:
    clipboard, _fake_host = environment
    field = Element(1, "AXTextField", "textfield", "Body", focused=True)
    target = Element(2, "AXButton", "button", "Paste", handle="paste")
    node = {"AXRole": "AXButton", "AXTitle": "Paste", "AXEnabled": True}
    confirmer = Confirmer(clipboard)
    executor = RecordingExecutor(FakeReader(node, TERMINAL), confirmer)

    result = executor.run(parse_line("press #2"), Snapshot(app=dict(TERMINAL), elements=[field, target]), "en")

    assert (result.status, result.detail) == (STALE, pasteguard.CHANGED)
    assert [risk.kind for risk in confirmer.questions] == ["terminal"]
    assert executor.presses == []
