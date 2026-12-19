"""A browser window of the benchmark's own.

The tasks open pages in the person's own browser (the system default), and going to a page
navigates the tab that is in front. In a browser the person already has open that would be their
tab. So before the tasks run, the benchmark opens a window for itself in that browser, makes sure
it is the one in front before each task, and closes it at the end; the person's windows and tabs
are left as they were. A browser the benchmark had to start is simply quit when it ends.
"""
from __future__ import annotations

import subprocess

OSASCRIPT = "/usr/bin/osascript"
TIMEOUT_S = 6.0
# A run needs one window, and another when a task closes it. Past this, no more are made.
MAX_WINDOWS = 6
# What makes a new window in each family of browser (data/fast.yaml: browser_scripting).
NEW_WINDOW = {"chromium": "make new window", "safari": "make new document"}


class BrowserWindow:
    def __init__(self, bundle_id: str, family: str, run=subprocess.run) -> None:
        self.bundle_id, self.family, self._run = bundle_id, family, run
        self.window_id: int | None = None
        self.made: list[int] = []      # every window this run made: all of them are closed at the end

    def _ask(self, *lines: str) -> str | None:
        """What the browser answers to a few lines of AppleScript, or None when it does not."""
        script = [f'tell application id "{self.bundle_id}"', *lines, "end tell"]
        argv = [OSASCRIPT]
        for line in script:
            argv += ["-e", line]
        try:
            done = self._run(argv, capture_output=True, text=True, timeout=TIMEOUT_S)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return (done.stdout or "").strip() if done.returncode == 0 else None

    def open(self) -> bool:
        """Make the benchmark's window and remember which one it is."""
        make = NEW_WINDOW.get(self.family)
        if make is None or len(self.made) >= MAX_WINDOWS:
            return False               # never a window more than a run can need, whatever goes wrong
        answer = self._ask(make, "return id of front window")
        if answer is None or not answer.isdigit():
            return False
        self.window_id = int(answer)
        self.made.append(self.window_id)
        return True

    def exists(self) -> bool:
        if self.window_id is None:
            return False
        # Asked this way and no other: Chrome answers false to `(id of every window) contains N`
        # for a window that is there, so every task got a window of its own and none was closed
        # (17 Dec 2026: 193 windows left open after an afternoon of runs).
        answer = self._ask(f"return exists (first window whose id is {self.window_id})")
        return answer == "true"

    def ensure(self) -> bool:
        """The benchmark's window, in front: made again when a task closed it."""
        if not self.exists() and not self.open():
            return False
        return self._ask(f"set index of (first window whose id is {self.window_id}) to 1", "activate") is not None

    def close(self) -> None:
        """Close the benchmark's window, and only that one."""
        for window_id in self.made:
            self._ask(f"if exists (first window whose id is {window_id}) then close (first window whose id is {window_id})")
        self.window_id, self.made = None, []
