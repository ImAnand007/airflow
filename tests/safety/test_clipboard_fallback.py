from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from tests.safety.menu_paste_support import APP, TERMINAL, FakeHost, RecordingConfirmer, snapshot
from tests.support.clipboard_guard import ClipboardGuard
from runtime import executor as executor_module
from runtime import host, keys, pointwords
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element
from runtime.executor import DONE, FAILED, STALE, Executor
from runtime.pasteguard import CHANGED


class FallbackAS:
    def __init__(self, error: int = 0) -> None:
        self.error = error
        self.actions: dict[object, list[str]] = {}
        self.performed: list[tuple[object, str]] = []

    def AXUIElementPerformAction(self, handle: object, name: str) -> int:
        self.performed.append((handle, name))
        return self.error

    def AXUIElementCopyActionNames(self, handle: object, _: object) -> tuple[int, list[str]]:
        return 0, list(self.actions.get(handle, []))


class FallbackAX:
    def __init__(self, nodes: dict[str, dict[str, object]], error: int, hit: object) -> None:
        self.nodes = nodes
        self.AS = FallbackAS(error)
        self.hit = hit

    def attr_raw(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle: object, name: str) -> object:
        return self.attr_raw(handle, name)

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle: object, name: str, value: object) -> int:
        return 0

    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def element_at(self, pid: int, x: float, y: float) -> object:
        return self.hit


class FallbackReader:
    def __init__(self, nodes: dict[str, dict[str, object]] | None = None, error: int = 0,
                 hit: object = None, app: dict[str, object] | None = None) -> None:
        self.ax = FallbackAX(nodes or {}, error, hit)
        self.app = dict(app or APP)

    def front(self) -> dict[str, object]:
        return dict(self.app)

    def actual_front(self) -> dict[str, object]:
        return dict(self.app)

    def pump(self, seconds: float) -> None:
        return None


class FallbackExecutor(Executor):
    def __init__(self, reader: FallbackReader, confirmer=None,
                 read_point: Callable[[object, int, float, float], pointwords.Under] | None = None) -> None:
        super().__init__(reader, confirmer or RecordingConfirmer(), read_point=read_point)
        self.presses: list[str] = []

    def _point_at(self, el, snap=None) -> bool:
        return True

    def _press(self, combo: str) -> bool:
        self.presses.append(combo)
        return True


@pytest.fixture
def environment() -> Iterator[tuple[ClipboardGuard, dict[str, object]]]:
    clipboard = ClipboardGuard()
    clipboard.set("hola")
    state: dict[str, object] = {"secure": False, "error": None}
    host.set_host(FakeHost(clipboard, state))
    try:
        yield clipboard, state
    finally:
        command_target.clear()
        host.set_host(None)
        keys.acting_on(None)


@pytest.fixture
def clicks(monkeypatch: pytest.MonkeyPatch) -> list[tuple[float, float]]:
    recorded: list[tuple[float, float]] = []

    def record(x: float, y: float, *args: object, **kwargs: object) -> bool:
        recorded.append((x, y))
        return True

    monkeypatch.setattr(executor_module.keys, "click", record)
    monkeypatch.setattr(executor_module.keys, "glide_to", lambda *args, **kwargs: True)
    return recorded


def _paste_item() -> Element:
    return Element(id=1, role="AXMenuItem", kind="menu", label="Edit > Paste", handle="paste",
                   frame=[100.0, 100.0, 120.0, 20.0])


def _paste_nodes() -> dict[str, dict[str, object]]:
    return {"paste": {"AXRole": "AXMenuItem", "AXTitle": "Paste", "AXEnabled": True}}


@pytest.mark.parametrize("line", ["press #1", "open #1"])
def test_a_seen_paste_control_without_a_handle_is_not_clicked(
        environment: tuple[ClipboardGuard, dict[str, object]], clicks: list[tuple[float, float]], line: str) -> None:
    target = Element(id=1, role="AXButton", kind="button", label="Paste",
                     frame=[100.0, 50.0, 40.0, 20.0], seen=True)
    executor = FallbackExecutor(
        FallbackReader(),
        read_point=lambda reader, pid, x, y: pointwords.Under(words="Paste"),
    )

    result = executor.run(parse_line(line), snapshot(target), "en")

    assert result.status == FAILED
    assert clicks == [] and executor.presses == []


def test_a_paste_control_with_unsupported_axpress_is_not_clicked(
        environment: tuple[ClipboardGuard, dict[str, object]], clicks: list[tuple[float, float]]) -> None:
    reader = FallbackReader(_paste_nodes(), error=executor_module.AX_ACTION_UNSUPPORTED, hit="paste")
    executor = FallbackExecutor(reader)

    result = executor.run(parse_line("press #1"), snapshot(_paste_item()), "en")

    assert result.status == FAILED
    assert clicks == [] and executor.presses == []
    assert reader.ax.AS.performed == [("paste", "AXPress")]


def test_a_paste_control_under_secure_input_with_unsupported_axpress_is_not_clicked(
        environment: tuple[ClipboardGuard, dict[str, object]], clicks: list[tuple[float, float]]) -> None:
    _clipboard, state = environment
    state["secure"] = True
    reader = FallbackReader(_paste_nodes(), error=executor_module.AX_ACTION_UNSUPPORTED, hit="paste")
    confirmer = RecordingConfirmer()
    executor = FallbackExecutor(reader, confirmer)

    result = executor.run(parse_line("press #1"), snapshot(_paste_item()), "en")

    assert result.status == FAILED
    assert [risk.kind for risk in confirmer.questions] == ["credentials"]
    assert clicks == [] and executor.presses == []


def test_a_paste_control_still_activates_through_axpress(
        environment: tuple[ClipboardGuard, dict[str, object]], clicks: list[tuple[float, float]]) -> None:
    target = Element(id=1, role="AXButton", kind="button", label="Paste", handle="paste",
                     frame=[100.0, 100.0, 80.0, 20.0])
    nodes = {"paste": {"AXRole": "AXButton", "AXTitle": "Paste", "AXEnabled": True}}
    reader = FallbackReader(nodes)
    executor = FallbackExecutor(reader)

    result = executor.run(parse_line("press #1"), snapshot(target), "en")

    assert result.status == DONE
    assert clicks == [] and executor.presses == []
    assert reader.ax.AS.performed == [("paste", "AXPress")]


def test_an_unrelated_unsupported_control_still_clicks_at_a_verified_hit(
        environment: tuple[ClipboardGuard, dict[str, object]], clicks: list[tuple[float, float]]) -> None:
    target = Element(id=1, role="AXButton", kind="button", label="Archivo", handle="button",
                     frame=[100.0, 100.0, 40.0, 20.0])
    nodes = {"button": {"AXRole": "AXButton", "AXTitle": "Archivo", "AXEnabled": True}}
    reader = FallbackReader(nodes, error=executor_module.AX_ACTION_UNSUPPORTED, hit="button")
    executor = FallbackExecutor(reader)

    result = executor.run(parse_line("press #1"), snapshot(target), "en")

    assert (result.status, result.fallback) == (DONE, "pixel")
    assert clicks == [(120.0, 110.0)] and executor.presses == []


@pytest.mark.parametrize("show_menu_error", [0, executor_module.AX_ACTION_UNSUPPORTED])
def test_a_paste_menu_item_is_not_right_clicked_when_ax_show_menu_is_unavailable(
        environment: tuple[ClipboardGuard, dict[str, object]], clicks: list[tuple[float, float]],
        monkeypatch: pytest.MonkeyPatch, show_menu_error: int) -> None:
    monkeypatch.setattr(executor_module, "MENU_WAIT_S", 0.0)
    reader = FallbackReader(_paste_nodes(), error=show_menu_error, hit="paste")
    if show_menu_error:
        reader.ax.AS.actions["paste"] = ["AXShowMenu"]
    executor = FallbackExecutor(reader)

    result = executor.run(parse_line("menu #1"), snapshot(_paste_item()), "en")

    assert result.status == FAILED
    assert clicks == [] and executor.presses == []


def test_a_guarded_paste_menu_item_checks_revision_before_activation(
        environment: tuple[ClipboardGuard, dict[str, object]], clicks: list[tuple[float, float]]) -> None:
    clipboard, _state = environment
    reader = FallbackReader(_paste_nodes(), error=executor_module.AX_ACTION_UNSUPPORTED, hit="paste", app=TERMINAL)
    confirmer = RecordingConfirmer(after=lambda: clipboard.set("otro"))
    executor = FallbackExecutor(reader, confirmer)

    result = executor.run(parse_line("press #1"), snapshot(_paste_item(), app=TERMINAL), "en")

    assert (result.status, result.detail) == (STALE, CHANGED)
    assert clicks == [] and executor.presses == []
    assert reader.ax.AS.performed == []
