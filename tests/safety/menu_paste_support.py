from __future__ import annotations

from collections.abc import Callable

from tests.support.clipboard_guard import ClipboardGuard

from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, Executor, Result
from runtime.safety import Risk

APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1, "path": "/Applications/Notes.app"}
TERMINAL = {"name": "Terminal", "bundle_id": "com.apple.Terminal", "pid": 2,
            "path": "/System/Applications/Utilities/Terminal.app"}


class FakeGuards:
    def __init__(self, state: dict[str, object]) -> None:
        self.state = state

    def secure_input_active(self) -> bool:
        if self.state["error"] is not None:
            raise self.state["error"]

        return bool(self.state["secure"])


class FakeHost:
    def __init__(self, clipboard: ClipboardGuard, state: dict[str, object]) -> None:
        self.clipboard = clipboard
        self.guards = FakeGuards(state)


class FakeAS:
    def __init__(self) -> None:
        self.performed: list[tuple[object, str]] = []
        self.error = 0

    def AXUIElementPerformAction(self, handle: object, name: str) -> int:
        self.performed.append((handle, name))
        return self.error if name == "AXPress" else 0


class FakeAX:
    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.nodes = nodes
        self.AS = FakeAS()

    def attr_raw(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle: object, name: str, value: object) -> int:
        return 0

    def app_element(self, pid: int) -> str:
        return f"app{pid}"


class FakeReader:
    def __init__(self, nodes: dict[str, dict[str, object]], app: dict[str, object]) -> None:
        self.ax = FakeAX(nodes)
        self.app = app

    def front(self) -> dict[str, object]:
        return dict(self.app)

    def actual_front(self) -> dict[str, object]:
        return dict(self.app)


class RecordingConfirmer:
    def __init__(self, answer: bool = True, after: Callable[[], None] | None = None) -> None:
        self.answer = answer
        self.after = after
        self.questions: list[Risk] = []

    def ask(self, question: str, risk: Risk, lang_code: str) -> bool:
        self.questions.append(risk)
        if self.after is not None:
            self.after()

        return self.answer


class RecordingExecutor(Executor):
    def __init__(self, reader: FakeReader, confirmer: RecordingConfirmer) -> None:
        super().__init__(reader, confirmer)
        self.presses: list[str] = []
        self.pressed: list[str] = []

    def _point_at(self, el, snap=None) -> bool:
        return True

    def _press(self, combo: str) -> bool:
        self.presses.append(combo)
        return True

    def _do_press(self, action, element, snapshot, risk) -> Result:
        self.pressed.append(action.line())
        return Result(DONE, action.line(), risk=risk.kind if risk else None)


class PressingExecutor(Executor):
    def __init__(self, reader: FakeReader, confirmer: RecordingConfirmer) -> None:
        super().__init__(reader, confirmer)
        self.presses: list[str] = []

    def _point_at(self, el, snap=None) -> bool:
        return True

    def _press(self, combo: str) -> bool:
        self.presses.append(combo)
        return True


def element(label: str, handle: object = None, **kw: object) -> Element:
    return Element(id=kw.pop("id", 1), role=kw.pop("role", "AXMenuItem"), kind=kw.pop("kind", "menu"),
                   label=label, handle=handle, **kw)


def snapshot(*elements: Element, app: dict[str, object] = APP,
             context_menu: bool = False) -> Snapshot:
    return Snapshot(app=dict(app), elements=list(elements), context_menu=context_menu)


def _run(environment: tuple[ClipboardGuard, dict[str, object]], line: str, elements: list[Element],
         answer: bool = True, after: Callable[[], None] | None = None,
         app: dict[str, object] = APP, context_menu: bool = False,
         ) -> tuple[Result, RecordingExecutor, RecordingConfirmer]:
    reader = FakeReader({}, app)
    for target in elements:
        if target.handle is not None:
            title = target.label.rsplit(" > ", 1)[-1]
            reader.ax.nodes[target.handle] = {"AXRole": target.role, "AXTitle": title, "AXEnabled": True}
    confirmer = RecordingConfirmer(answer, after)
    executor = RecordingExecutor(reader, confirmer)
    result = executor.run(parse_line(line), snapshot(*elements, app=app, context_menu=context_menu), "en")

    return result, executor, confirmer
