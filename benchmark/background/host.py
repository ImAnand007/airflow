from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Callable

from benchmark.background.limits import (USER_APP_FRONT_TIMEOUT_IN_SECONDS, USER_APP_LAUNCH_TIMEOUT_IN_SECONDS,
                                         WATCH_AFTER_AGENT_IN_SECONDS)
from benchmark.background.probe import MacProbe
from benchmark.background.schema import AppSighting, Watched
from benchmark.witness import Witness
from runtime import lang as L

USER_APP_MODULE = "benchmark.background.userapp"
PUMP_IN_SECONDS = 0.05
TARGET_PIN_TIMEOUT_IN_SECONDS = 2.0
USER_APP_QUIT_TIMEOUT_IN_SECONDS = 3.0
TEXT_SEARCH_DEPTH = 4


def enable_background() -> None:
    """Turn background work on for this run, as the setting does, and fail when it stays off."""
    from runtime import target as command_target
    from runtime.fast import config

    config().setdefault("background", {})["enabled"] = True
    if not command_target.is_enabled():
        raise RuntimeError("background work is still off: a saved preference turns it off")
    if not command_target.brings_window_forward():
        raise RuntimeError("background.bring_forward is false: the tasks that need the front cannot pass")


class RealBackgroundAgent:
    def __init__(self, context: dict, is_verbose: bool = False) -> None:
        self._context, self._is_verbose = context, is_verbose

    def begin(self) -> None:
        """Start a command as the key going down does: the product pins the app in front as its target."""
        live = self._context["live"]
        self._context["ex"].stop.clear()
        live.start()
        live.last_site = None
        live.speech_started()

    def __call__(self, request: str, lang: str) -> dict:
        """Finish the command begun with the request, while the user's app is in front."""
        began = time.monotonic()
        report = self._context["live"].finish(request, lang)
        if self._is_verbose:
            _print_actions(report)
        did_something = bool(report.actions or report.answer or report.error)
        return {"actions": [action["line"] for action in report.actions], "answer": report.answer,
                "steps": len(report.actions), "seconds": round(time.monotonic() - began, 2),
                "cloud_calls": report.cloud_calls, "cost_usd": report.cost_usd, "stopped_because": report.error,
                "error": "" if did_something else "nothing was done"}


class RealBackgroundHost:
    def __init__(self, host: object, launch: Callable[..., subprocess.Popen] = subprocess.Popen) -> None:
        self._host, self._launch = host, launch
        self._reader = host.ctx["reader"]
        self._user_app: subprocess.Popen | None = None

    def run_line(self, line: str) -> None:
        """Run one starting line, with its app in front."""
        self._host.run_line(line)

    def state(self) -> dict:
        """The state of the app in front, with the scratch folder."""
        return self._host.state()

    def stop(self) -> None:
        """Ask the running command to stop."""
        self._host.stop()

    def browsers(self) -> set[str]:
        """The bundle ids of the browsers the configuration knows."""
        return self._host.browsers()

    def front_app(self) -> AppSighting | None:
        """The app the system has in front now."""
        record = self._reader.actual_front()
        if not record or not record.get("pid"):
            return None
        return AppSighting(int(record["pid"]), str(record.get("bundle_id") or ""), str(record.get("path") or ""))

    def show_user_app(self) -> AppSighting | None:
        """Start the benchmark's own user app and wait until it is in front."""
        self._user_app = self._launch([sys.executable, "-m", USER_APP_MODULE], cwd=L.ROOT)
        pid = self._user_app.pid
        if not self._wait_until(lambda: self._has_window(pid), USER_APP_LAUNCH_TIMEOUT_IN_SECONDS):
            return None

        ax = self._reader.ax
        ax.set_attr(ax.app_element(pid), "AXFrontmost", True)
        if not self._wait_until(lambda: self._front_pid() == pid, USER_APP_FRONT_TIMEOUT_IN_SECONDS):
            return None
        return AppSighting(pid, "")

    def stays_in_front(self, user: AppSighting, quiet_in_seconds: float = 1.0, timeout_in_seconds: float = 6.0) -> bool:
        """Wait until the user's app has been in front for a whole quiet moment, putting it back
        when the app the stage launched takes the front late. False when it never settles."""
        deadline = time.monotonic() + timeout_in_seconds
        quiet_since = time.monotonic()
        while time.monotonic() < deadline:
            if self._front_pid() != user.pid:
                ax = self._reader.ax
                ax.set_attr(ax.app_element(user.pid), "AXFrontmost", True)
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since >= quiet_in_seconds:
                return True
            self._reader.pump(PUMP_IN_SECONDS)
        return False

    def watch(self, watched: Watched) -> Witness:
        """A witness over the real screen."""
        return Witness(MacProbe(), watched)

    def state_of(self, target: AppSighting) -> dict:
        """The state of the target's window, read while another app is in front."""
        from runtime import target as command_target

        pinned = command_target.pin(self._reader, app_path=target.path, timeout=TARGET_PIN_TIMEOUT_IN_SECONDS)
        if pinned is None or pinned.pid != target.pid:
            command_target.clear()
            return {"front_app": target.bundle_id, "labels": [], "sandbox": self._host.sandbox}

        try:
            return self._host.state()
        finally:
            command_target.clear()

    def close_target_window(self, target: AppSighting) -> bool:
        """Press the close button of the target's window, as the user would, without activating it."""
        from runtime import target as command_target
        from runtime import targetwindow

        pinned = command_target.current()
        window = pinned.window if pinned is not None and pinned.pid == target.pid else None
        if window is None:
            window, _ = targetwindow.window_of(self._reader, target.pid)
        button = self._reader.ax.attr_raw(window, "AXCloseButton") if window is not None else None
        if button is None:
            return False
        return self._reader.ax.AS.AXUIElementPerformAction(button, "AXPress") == 0

    def text_typed_in_user_app(self) -> str:
        """What the user's window holds: the benchmark never types there, so anything is a leak."""
        if self._user_app is None or self._user_app.poll() is not None:
            return ""
        ax = self._reader.ax
        window = ax.attr_raw(ax.app_element(self._user_app.pid), "AXFocusedWindow")
        return _text_area_value(ax, window, TEXT_SEARCH_DEPTH) if window is not None else ""

    def wait_for_late_effects(self) -> None:
        """Turn the main run loop a moment: an app opened in the background may still come forward."""
        self._reader.pump(WATCH_AFTER_AGENT_IN_SECONDS)

    def tidy(self) -> None:
        """Quit the user app, then leave the Mac as the ordinary host does."""
        self._quit_user_app()
        self._host.tidy()

    def close(self) -> None:
        """The end of the run."""
        self._quit_user_app()
        self._host.close()

    def _quit_user_app(self) -> None:
        if self._user_app is None:
            return

        self._user_app.terminate()
        try:
            self._user_app.wait(timeout=USER_APP_QUIT_TIMEOUT_IN_SECONDS)
        except subprocess.TimeoutExpired:
            self._user_app.kill()
            self._user_app.wait()
        self._user_app = None

    def _has_window(self, pid: int) -> bool:
        ax = self._reader.ax
        return bool(ax.attr_raw(ax.app_element(pid), "AXWindows"))

    def _front_pid(self) -> int:
        record = self._reader.actual_front() or {}
        return int(record.get("pid") or 0)

    def _wait_until(self, condition: Callable[[], bool], timeout_in_seconds: float) -> bool:
        deadline = time.monotonic() + timeout_in_seconds
        while time.monotonic() < deadline:
            if condition():
                return True
            self._reader.pump(PUMP_IN_SECONDS)
        return condition()


def _print_actions(report: object) -> None:
    for action in report.actions:
        print(f"      {action['line'][:100]}  {action.get('status', '')}  {action.get('detail', '')[:60]}", flush=True)
    if report.error:
        print(f"      stopped: {report.error[:160]}", flush=True)


def _text_area_value(ax: object, element: object, depth: int) -> str:
    if ax.attr(element, "AXRole") == "AXTextArea":
        return str(ax.attr(element, "AXValue") or "")
    if depth == 0:
        return ""

    for child in ax.attr_raw(element, "AXChildren") or ():
        found = _text_area_value(ax, child, depth - 1)
        if found:
            return found
    return ""
