"""A panel left open on a window that existed before is dismissed through its cancel or close
button, never its default button, and a panel with no such button is reported. No Mac: the tree is
a fake read through the accessibility attributes.
"""
from __future__ import annotations

from benchmark.cleanup import WindowCleanup


class Actions:
    def __init__(self) -> None:
        self.pressed: list[str] = []

    def AXUIElementPerformAction(self, element: str, action: str) -> int:
        self.pressed.append(element)
        return 0


class FakeAX:
    def __init__(self, nodes: dict, actions: Actions) -> None:
        self.nodes, self.AS = nodes, actions

    def app_element(self, pid: int) -> str:
        return f"app:{pid}"

    def attr_raw(self, element: str, name: str) -> object:
        return self.nodes.get(element, {}).get(name)

    def attr(self, element: str, name: str) -> object:
        return self.attr_raw(element, name)


class Screen:
    """A fake Mac: apps, their windows and a panel of buttons opened on a window."""

    def __init__(self) -> None:
        self.nodes: dict[str, dict] = {}
        self.pids: list[int] = []
        self.actions = Actions()
        self.ax = FakeAX(self.nodes, self.actions)
        self.next_number = 1000

    def add_app(self, pid: int) -> None:
        self.pids.append(pid)
        self.nodes[f"app:{pid}"] = {"AXWindows": []}

    def open_window(self, pid: int) -> str:
        number = self.next_number
        self.next_number += 1
        window = f"w{number}"
        self.nodes[window] = {"AXRole": "AXWindow", "AXWindowNumber": number,
                              "AXChildren": [f"{window}/close"], "AXCloseButton": f"{window}/close"}
        self.nodes[f"{window}/close"] = {"AXRole": "AXButton"}
        self.nodes[f"app:{pid}"]["AXWindows"].append(window)
        return window

    def add_panel(self, window: str, role: str = "AXSheet", subrole: str = "",
                  buttons: tuple[tuple[str, str], ...] = (("cancel", "AXCancelButton"),
                                                          ("open", "AXDefaultButton"))) -> str:
        """A sheet or dialog of buttons on a window, one (name, subrole) for each button."""
        panel, group = f"{window}/panel", f"{window}/panel group"
        self.nodes[window]["AXChildren"].append(panel)
        self.nodes[panel] = {"AXRole": role, "AXSubrole": subrole, "AXChildren": [group]}
        self.nodes[group] = {"AXRole": "AXGroup", "AXChildren": []}
        for name, button_subrole in buttons:
            button = f"{panel}/{name}"
            self.nodes[group]["AXChildren"].append(button)
            self.nodes[button] = {"AXRole": "AXButton", "AXSubrole": button_subrole, "AXTitle": name}
        return panel


class FakeReader:
    def __init__(self, screen: Screen) -> None:
        self.ax, self._screen = screen.ax, screen

    def running_apps(self) -> list[dict]:
        return [{"pid": pid} for pid in self._screen.pids]

    def pump(self, seconds: float = 0.05) -> None:
        pass


def _cleanup(screen: Screen) -> WindowCleanup:
    return WindowCleanup(FakeReader(screen), sleep=lambda _: None)


def test_a_sheet_on_a_pre_existing_window_is_dismissed_by_its_cancel_button() -> None:
    screen = Screen()
    screen.add_app(41)
    window = screen.open_window(41)
    cleanup = _cleanup(screen)
    screen.add_panel(window)

    reason = cleanup.close_opened()

    assert reason == ""
    assert screen.actions.pressed == [f"{window}/panel/cancel"]


def test_a_dialog_on_a_pre_existing_window_is_dismissed_by_its_walked_close_button() -> None:
    screen = Screen()
    screen.add_app(41)
    window = screen.open_window(41)
    cleanup = _cleanup(screen)
    screen.add_panel(window, role="AXWindow", subrole="AXDialog",
                     buttons=(("open", "AXDefaultButton"), ("close", "AXCloseButton")))

    reason = cleanup.close_opened()

    assert reason == ""
    assert screen.actions.pressed == [f"{window}/panel/close"]


def test_a_panel_with_only_a_default_button_is_reported_and_not_pressed() -> None:
    screen = Screen()
    screen.add_app(41)
    window = screen.open_window(41)
    cleanup = _cleanup(screen)
    screen.add_panel(window, buttons=(("open", "AXDefaultButton"),))

    reason = cleanup.close_opened()

    assert "no cancel or close" in reason
    assert screen.actions.pressed == []


def test_a_window_with_no_panel_is_left_alone() -> None:
    screen = Screen()
    screen.add_app(41)
    screen.open_window(41)
    cleanup = _cleanup(screen)

    reason = cleanup.close_opened()

    assert reason == ""
    assert screen.actions.pressed == []
