"""The window and tab cleanup a task run does on its own: what it opened is closed, never what was
there before, and a cleanup that fails is said, not raised. No Mac: the accessibility tree is a fake.
"""
from __future__ import annotations

from benchmark import tasks as T
from benchmark.cleanup import SheetButton, WindowCleanup, discard_index


class Actions:
    def __init__(self, error: int = 0) -> None:
        self.error = error
        self.pressed: list[str] = []

    def AXUIElementPerformAction(self, element: str, action: str) -> int:
        self.pressed.append(element)
        return self.error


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
    """A fake Mac: apps, their windows and their tabs, read through the accessibility attributes."""

    def __init__(self) -> None:
        self.nodes: dict[str, dict] = {}
        self.pids: list[int] = []
        self.actions = Actions()
        self.ax = FakeAX(self.nodes, self.actions)
        self.next_number = 1000

    def add_app(self, pid: int) -> None:
        self.pids.append(pid)
        self.nodes[f"app:{pid}"] = {"AXWindows": []}

    def open_window(self, pid: int, tabs: int = 0) -> str:
        number = self.next_number
        self.next_number += 1
        window = f"w{number}"
        self.nodes[window] = {"AXRole": "AXWindow", "AXWindowNumber": number,
                              "AXChildren": [f"{window}/close"], "AXCloseButton": f"{window}/close"}
        self.nodes[f"{window}/close"] = {"AXRole": "AXButton"}
        self.nodes[f"app:{pid}"]["AXWindows"].append(window)
        for _ in range(tabs):
            self.add_tab(window)

        return window

    def add_tab(self, window: str) -> str:
        group = f"{window}/tabs"
        if group not in self.nodes:
            self.nodes[window]["AXChildren"].append(group)
            self.nodes[group] = {"AXRole": "AXTabGroup", "AXChildren": []}
        tab = f"{group}/tab{len(self.nodes[group]['AXChildren'])}"
        self.nodes[group]["AXChildren"].append(tab)
        self.nodes[tab] = {"AXRole": "AXRadioButton", "AXChildren": [f"{tab}/close"],
                           "AXCloseButton": f"{tab}/close"}
        self.nodes[f"{tab}/close"] = {"AXRole": "AXButton"}

        return tab

    def with_sheet(self, window: str, buttons: int) -> str:
        """Attach a save sheet of `buttons` buttons to `window`, none of them marked default or cancel."""
        sheet, group = f"{window}/sheet", f"{window}/sheet group"
        self.nodes[window]["AXSheets"] = [sheet]
        self.nodes[sheet] = {"AXRole": "AXSheet", "AXChildren": [group]}
        self.nodes[group] = {"AXRole": "AXGroup", "AXChildren": [f"{sheet}/button{i}" for i in range(buttons)]}
        for index in range(buttons):
            self.nodes[f"{sheet}/button{index}"] = {"AXRole": "AXButton", "AXTitle": f"Choice {index}"}

        return sheet


class FakeReader:
    def __init__(self, screen: Screen, failing: bool = False) -> None:
        self.ax, self._screen, self._failing = screen.ax, screen, failing

    def running_apps(self) -> list[dict]:
        if self._failing:
            raise OSError("no Accessibility")
        return [{"pid": pid} for pid in self._screen.pids]

    def pump(self, seconds: float = 0.05) -> None:
        pass


def _cleanup(screen: Screen, failing: bool = False) -> WindowCleanup:
    return WindowCleanup(FakeReader(screen, failing), sleep=lambda _: None)


# --- choosing the discarding button ---------------------------------------------------------


def test_the_discard_is_the_button_that_is_neither_default_nor_cancel() -> None:
    buttons = [SheetButton(True, False), SheetButton(False, False), SheetButton(False, True)]

    assert discard_index(buttons) == 1


def test_the_discard_is_the_first_button_when_the_sheet_marks_none() -> None:
    assert discard_index([SheetButton(False, False)] * 3) == 0


def test_there_is_no_discard_button_in_an_empty_sheet() -> None:
    assert discard_index([]) is None


# --- closing what a task opened -------------------------------------------------------------


def test_a_window_opened_after_the_record_is_closed_by_its_close_button() -> None:
    screen = Screen()
    screen.add_app(41)
    screen.open_window(41)
    cleanup = _cleanup(screen)
    opened = screen.open_window(41)

    reason = cleanup.close_opened()

    assert reason == ""
    assert screen.actions.pressed == [f"{opened}/close"]


def test_a_window_that_was_open_before_the_record_is_never_touched() -> None:
    screen = Screen()
    screen.add_app(41)
    screen.open_window(41)
    cleanup = _cleanup(screen)

    reason = cleanup.close_opened()

    assert reason == ""
    assert screen.actions.pressed == []


def test_a_new_tab_in_a_window_that_existed_before_is_closed_alone() -> None:
    screen = Screen()
    screen.add_app(41)
    window = screen.open_window(41, tabs=1)
    cleanup = _cleanup(screen)
    tab = screen.add_tab(window)

    reason = cleanup.close_opened()

    assert reason == ""
    assert screen.actions.pressed == [f"{tab}/close"]


def test_a_window_opened_after_the_record_is_closed_whole_with_its_tabs() -> None:
    screen = Screen()
    screen.add_app(41)
    screen.open_window(41)
    cleanup = _cleanup(screen)
    window = screen.open_window(41, tabs=2)

    cleanup.close_opened()

    assert screen.actions.pressed == [f"{window}/close"]


def test_a_save_sheet_is_answered_with_the_button_that_discards() -> None:
    screen = Screen()
    screen.add_app(41)
    screen.open_window(41)
    cleanup = _cleanup(screen)
    window = screen.open_window(41)
    sheet = screen.with_sheet(window, buttons=3)

    reason = cleanup.close_opened()

    assert reason == ""
    assert screen.actions.pressed == [f"{window}/close", f"{sheet}/button0"]


def test_two_windows_of_one_app_are_told_apart_by_their_numbers() -> None:
    screen = Screen()
    screen.add_app(41)
    screen.open_window(41)
    cleanup = _cleanup(screen)
    opened = screen.open_window(41)

    cleanup.close_opened()

    assert screen.actions.pressed == [f"{opened}/close"]


# --- what a failed cleanup says -------------------------------------------------------------


def test_a_press_that_fails_is_said_and_is_not_raised() -> None:
    screen = Screen()
    screen.add_app(41)
    screen.open_window(41)
    screen.actions.error = -25206
    cleanup = _cleanup(screen)
    screen.open_window(41)

    reason = cleanup.close_opened()

    assert "the press failed" in reason
    assert reason.startswith("41:")


def test_a_mac_that_cannot_be_read_closes_nothing_and_says_so() -> None:
    screen = Screen()
    screen.add_app(41)
    screen.open_window(41)
    reader = FakeReader(screen, failing=True)
    cleanup = WindowCleanup(reader, sleep=lambda _: None)

    reason = cleanup.close_opened()

    assert "no Accessibility" in reason
    assert screen.actions.pressed == []


def test_nothing_is_closed_when_no_window_could_be_read_as_open() -> None:
    screen = Screen()
    screen.add_app(41)
    cleanup = _cleanup(screen)
    screen.open_window(41)

    reason = cleanup.close_opened()

    assert reason == "no window could be read"
    assert screen.actions.pressed == []


# --- what the task row says about a cleanup that failed -------------------------------------


class FakeHost:
    def __init__(self, state: dict | None = None, cleanup_reason: str = "") -> None:
        self.state_, self.cleanup_reason, self.tidied = dict(state or {}), cleanup_reason, 0

    def run_line(self, line: str) -> None:
        return None

    def state(self) -> dict:
        return {**self.state_, "seen_text": []}

    def tidy(self) -> str:
        self.tidied += 1
        return self.cleanup_reason


def _task(expect: tuple) -> T.Task:
    return T.Task(id="t", say={"es": "hola", "en": "hi"}, start=(), expect=expect,
                  max_seconds=5.0, tags=("web",))


def _agent(**result):
    def call(request: str, lang: str) -> dict:
        return result
    return call


def test_a_cleanup_that_failed_is_reported_in_the_row_without_failing_the_task() -> None:
    host = FakeHost(cleanup_reason="41:1000: the press failed")

    result = T.run_task(_task(expect=()), "es", _agent(error=""), host)

    assert result.ok is True
    assert result.reason == "cleanup: 41:1000: the press failed"
    assert host.tidied == 1


def test_a_failed_task_keeps_its_reason_next_to_the_cleanup_failure() -> None:
    host = FakeHost({"url": "https://other.example"}, cleanup_reason="41:1000: the window has no close button")

    result = T.run_task(_task(expect=(("url_contains", "example.com"),)), "es", _agent(error=""), host)

    assert result.ok is False
    assert "does not contain" in result.reason
    assert "cleanup: 41:1000" in result.reason
