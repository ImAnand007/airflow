from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

AX_CANCEL_BUTTON = "AXCancelButton"
AX_CHILDREN = "AXChildren"
AX_CLOSE_BUTTON = "AXCloseButton"
AX_DEFAULT_BUTTON = "AXDefaultButton"
AX_PRESS = "AXPress"
AX_RADIO_BUTTON = "AXRadioButton"
AX_ROLE = "AXRole"
AX_SHEET = "AXSheet"
AX_SHEETS = "AXSheets"
AX_SUBROLE = "AXSubrole"
AX_TAB = "AXTab"
AX_TAB_GROUP = "AXTabGroup"
AX_WEB_AREA = "AXWebArea"
AX_WINDOW = "AXWindow"
AX_WINDOW_NUMBER = "AXWindowNumber"
AX_WINDOWS = "AXWindows"
BUTTON_ROLE = "AXButton"
PRESS_DONE = 0
MAXIMUM_TREE_DEPTH = 3
NO_RECORD = "no window could be read"
SHEET_READ_ATTEMPTS = 3
SHEET_POLL_IN_SECONDS = 0.15
CLOSE_SUBROLES = frozenset({AX_CANCEL_BUTTON, AX_CLOSE_BUTTON})
DIALOG_SUBROLES = frozenset({"AXDialog", "AXSystemDialog"})
TAB_ROLES = frozenset({AX_TAB, AX_RADIO_BUTTON})


class Reader(Protocol):
    ax: object

    def running_apps(self) -> list[dict]: ...

    def pump(self, seconds: float = 0.05) -> None: ...


@dataclass(frozen=True)
class SheetButton:
    is_default: bool
    is_cancel: bool


@dataclass(frozen=True)
class OpenWindow:
    element: object
    tabs: tuple[object, ...]


def discard_index(buttons: list[SheetButton]) -> int | None:
    """The button that discards the changes: the one that is neither default nor cancel, else the first.

    The save sheets this system shows expose no default or cancel attribute, so the platform's own
    order decides and the discarding button is the first one.
    """
    if not buttons:
        return None
    unmarked = [index for index, button in enumerate(buttons) if not button.is_default and not button.is_cancel]
    if len(unmarked) == 1:
        return unmarked[0]
    return 0


class WindowCleanup:
    """Closes the windows and tabs a task left behind, so a run leaves the Mac as it found it.

    `remember` takes what is open now; `close_opened` closes whatever appeared since, closing a
    window by its close button and answering a save sheet with the button that discards. A window
    that was open at the last `remember` is never touched.
    """

    def __init__(self, reader: Reader, sleep: Callable[[float], None] | None = None) -> None:
        self._reader = reader
        self._sleep = sleep or reader.pump
        self._before: dict[str, int] = {}
        self._unrecorded = NO_RECORD
        self.remember()

    def remember(self) -> None:
        """Record the windows and tabs open now: a task may close only what appears after this."""
        try:
            counts = self._counts()
        except Exception as error:  # noqa: BLE001  a Mac that cannot be read records nothing, and closes nothing
            self._before, self._unrecorded = {}, str(error)
            return
        self._before, self._unrecorded = counts, "" if counts else NO_RECORD

    def close_opened(self) -> str:
        """Close every window and tab that appeared since the last `remember`; the reason when one could not be closed."""
        if self._unrecorded:
            return self._unrecorded
        try:
            opened = self._open_windows()
        except Exception as error:  # noqa: BLE001  a cleanup that fails is reported in the row, never fatal
            return str(error)
        reasons = [reason for identity, window in opened.items()
                   for reason in self._differences(identity, window, self._before)]
        return "; ".join(reasons)

    def _counts(self) -> dict[str, int]:
        return {identity: len(window.tabs) for identity, window in self._open_windows().items()}

    def _open_windows(self) -> dict[str, OpenWindow]:
        opened: dict[str, OpenWindow] = {}
        for app in self._reader.running_apps():
            pid = int(app.get("pid") or 0)
            if not pid:
                continue
            element = self._reader.ax.app_element(pid)
            for index, window in enumerate(self._reader.ax.attr_raw(element, AX_WINDOWS) or ()):
                opened[self._identity(pid, window, index)] = OpenWindow(window, tuple(self._tabs(window)))
        return opened

    def _identity(self, pid: int, window: object, index: int) -> str:
        number = self._reader.ax.attr(window, AX_WINDOW_NUMBER)
        if isinstance(number, int):
            return f"{pid}:{number}"
        from runtime.host import windowid
        exact = windowid.window_id(self._reader.ax, window)
        if exact is not None:
            return f"{pid}:{exact}"
        return f"{pid}:window {index}"

    def _differences(self, identity: str, window: OpenWindow, before: dict[str, int]) -> list[str]:
        if identity not in before:
            reason = self._close_window(window.element)
            return [f"{identity}: {reason}"] if reason else []
        reasons = []
        for tab in window.tabs[before[identity]:]:
            reason = self._close_tab(tab)
            if reason:
                reasons.append(f"{identity}: {reason}")
        panel_reason = self._dismiss_panel(window.element)
        if panel_reason:
            reasons.append(f"{identity}: {panel_reason}")
        return reasons

    def _tabs(self, window: object) -> list[object]:
        return self._tabs_within(window, MAXIMUM_TREE_DEPTH)

    def _tabs_within(self, element: object, depth: int) -> list[object]:
        if depth == 0:
            return []
        role = self._reader.ax.attr(element, AX_ROLE)
        if role == AX_WEB_AREA:
            return []
        children = self._reader.ax.attr_raw(element, AX_CHILDREN) or ()
        if role == AX_TAB_GROUP:
            return [child for child in children if self._reader.ax.attr(child, AX_ROLE) in TAB_ROLES]
        found = [element] if role == AX_TAB else []
        for child in children:
            found.extend(self._tabs_within(child, depth - 1))
        return found

    def _close_window(self, window: object) -> str:
        button = self._reader.ax.attr_raw(window, AX_CLOSE_BUTTON)
        if button is None:
            return "the window has no close button"
        reason = self._press(button)
        if reason:
            return reason
        return self._discard_sheet(window)

    def _close_tab(self, tab: object) -> str:
        button = self._reader.ax.attr_raw(tab, AX_CLOSE_BUTTON)
        return self._press(button) if button is not None else "the tab has no close button"

    def _dismiss_panel(self, window: object) -> str:
        """Dismiss a sheet or dialog left open on a window through its cancel or close button."""
        panel = self._panel_within(window, MAXIMUM_TREE_DEPTH)
        if panel is None:
            return ""
        button = self._cancel_or_close_button(panel)
        if button is None:
            return "an open panel has no cancel or close button"
        return self._press(button)

    def _panel_within(self, element: object, depth: int) -> object | None:
        """The first sheet or dialog inside an element, found by walking, or None."""
        if depth == 0:
            return None
        for child in self._reader.ax.attr_raw(element, AX_CHILDREN) or ():
            if self._is_panel(child):
                return child
            found = self._panel_within(child, depth - 1)
            if found is not None:
                return found
        return None

    def _is_panel(self, element: object) -> bool:
        """Whether an element is a sheet, or a window that is a dialog."""
        role = self._reader.ax.attr(element, AX_ROLE)
        if role == AX_SHEET:
            return True
        if role != AX_WINDOW:
            return False
        return self._reader.ax.attr(element, AX_SUBROLE) in DIALOG_SUBROLES

    def _cancel_or_close_button(self, panel: object) -> object | None:
        """A panel's cancel or close button, found by walking its buttons, never the default one."""
        for button in self._with_role(panel, BUTTON_ROLE, MAXIMUM_TREE_DEPTH):
            if self._reader.ax.attr(button, AX_SUBROLE) in CLOSE_SUBROLES:
                return button
        return None

    def _discard_sheet(self, window: object) -> str:
        for _ in range(SHEET_READ_ATTEMPTS):
            sheet = self._sheet(window)
            if sheet is not None:
                return self._discard(sheet)
            self._sleep(SHEET_POLL_IN_SECONDS)
        return ""

    def _sheet(self, window: object) -> object | None:
        sheets = self._reader.ax.attr_raw(window, AX_SHEETS) or ()
        if sheets:
            return sheets[0]
        children = self._reader.ax.attr_raw(window, AX_CHILDREN) or ()
        return next((child for child in children if self._reader.ax.attr(child, AX_ROLE) == AX_SHEET), None)

    def _discard(self, sheet: object) -> str:
        buttons = self._with_role(sheet, BUTTON_ROLE, MAXIMUM_TREE_DEPTH)
        default = self._reader.ax.attr_raw(sheet, AX_DEFAULT_BUTTON)
        cancel = self._reader.ax.attr_raw(sheet, AX_CANCEL_BUTTON)
        index = discard_index([SheetButton(button is default, button is cancel) for button in buttons])
        if index is None:
            return ""
        return self._press(buttons[index])

    def _with_role(self, element: object, role: str, depth: int) -> list[object]:
        if depth == 0:
            return []
        children = self._reader.ax.attr_raw(element, AX_CHILDREN) or ()
        found = [child for child in children if self._reader.ax.attr(child, AX_ROLE) == role]
        for child in children:
            found.extend(self._with_role(child, role, depth - 1))
        return found

    def _press(self, element: object) -> str:
        error = self._reader.ax.AS.AXUIElementPerformAction(element, AX_PRESS)
        return "" if error == PRESS_DONE else f"the press failed ({error})"
