from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.consent import Risk
from runtime.executor import REFUSED, Executor
from runtime.safety import Confirmer, StopFlag

APP = {"name": "App", "bundle_id": "com.apple.Notes", "pid": 1}


class FakeAX:
    def __init__(self, live: dict[str, dict[str, object]]) -> None:
        self.live = live
        self.pressed: list[tuple[str, str]] = []

    def attrs(self, handle: str, names: list[str]) -> dict[str, object]:
        return dict(self.live.get(handle, {}))

    def perform(self, handle: str, action: str) -> int:
        self.pressed.append((handle, action))
        return 0


class FakeReader:
    def __init__(self, live: dict[str, dict[str, object]] | None = None) -> None:
        self.ax = FakeAX(live or {})

    def front(self) -> dict[str, object]:
        return dict(APP)


class RecordingConfirmer(Confirmer):
    def __init__(self) -> None:
        self.questions: list[str] = []

    def ask(self, question: str, risk: Risk, lang_code: str) -> bool:
        self.questions.append(question)
        return True


class RecordingTakeover:
    def __init__(self, on_enter: Callable[[], None] | None = None) -> None:
        self.on_enter = on_enter
        self.entered = 0
        self.exited = 0

    @contextmanager
    def paused(self) -> Iterator[None]:
        self.entered += 1
        if self.on_enter is not None:
            self.on_enter()
        try:
            yield
        finally:
            self.exited += 1


def screen() -> Snapshot:
    return Snapshot(app=dict(APP), elements=[
        Element(id=1, role="AXButton", kind="button", label="Enviar", handle="h1"),
    ])


def test_ask_denies_when_stop_is_set_without_a_pause() -> None:
    stop = StopFlag()
    stop.set()
    confirmer = RecordingConfirmer()
    executor = Executor(FakeReader(), confirmer, stop, dry_run=True)

    assert executor._ask(Risk("send", "Enviar"), "en") is False
    assert confirmer.questions == []


def test_ask_denies_when_stop_is_set_before_a_pause_enters() -> None:
    stop = StopFlag()
    stop.set()
    takeover = RecordingTakeover()
    confirmer = RecordingConfirmer()
    executor = Executor(FakeReader(), confirmer, stop, dry_run=True, takeover=takeover)

    assert executor._ask(Risk("send", "Enviar"), "en") is False
    assert confirmer.questions == []


def test_ask_denies_when_stop_is_set_as_a_pause_enters() -> None:
    stop = StopFlag()
    takeover = RecordingTakeover(on_enter=stop.set)
    confirmer = RecordingConfirmer()
    executor = Executor(FakeReader(), confirmer, stop, dry_run=True, takeover=takeover)

    assert executor._ask(Risk("send", "Enviar"), "en") is False
    assert (takeover.entered, takeover.exited) == (1, 1)
    assert confirmer.questions == []


def test_risky_action_is_refused_without_a_dialog_when_stop_arrives_as_a_pause_enters() -> None:
    stop = StopFlag()
    takeover = RecordingTakeover(on_enter=stop.set)
    confirmer = RecordingConfirmer()
    reader = FakeReader({"h1": {"AXRole": "AXButton", "AXTitle": "Enviar"}})
    executor = Executor(reader, confirmer, stop, takeover=takeover)

    result = executor.run(parse_line("press #1"), screen(), "es")

    assert result.status == REFUSED and result.risk == "send"
    assert confirmer.questions == []
    assert reader.ax.pressed == []
