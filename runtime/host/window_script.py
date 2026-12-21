from __future__ import annotations

import subprocess
import unicodedata
from typing import Protocol

OSASCRIPT_PATH = "/usr/bin/osascript"
CURRENT_TAB_TIMEOUT_IN_SECONDS = 8
WINDOW_SCRIPT_TIMEOUT_IN_SECONDS = 8
LOADING_TIMEOUT_IN_SECONDS = 3
# A new tab gets the same three seconds a same-tab load gets to report its address, well inside
# the timeout of the call itself.
NEW_TAB_READ_TRIES = 30
NEW_TAB_READ_PAUSE_IN_SECONDS = 0.1


class ScriptProcess(Protocol):
    @property
    def returncode(self) -> int:
        """Exit code reported by the script process."""
        ...

    @property
    def stdout(self) -> str | None:
        """Standard output reported by the script process."""
        ...


class ScriptRunner(Protocol):
    def __call__(self, script: str, timeout_in_seconds: int) -> ScriptProcess | None:
        """Run one AppleScript and return its process, or None when it could not run."""
        ...


def window_script(app: str, kind: str, frame: list[float], title: str, url: str) -> str:
    """The AppleScript that loads `url` in the one browser window at `frame` whose title matches."""
    try:
        application = _quoted(app)
        window_title = _quoted(title)
        address = _quoted(url)
    except ValueError:
        return ""

    x, y, w, h = (int(round(value)) for value in frame)
    tab, name = ("current tab", "name") if kind == "safari" else ("active tab", "title")
    return (f"tell application {application}\n"
            f" set there to {{}}\n"
            f" repeat with w in windows\n"
            f"  if (bounds of w) is {{{x}, {y}, {x + w}, {y + h}}} then set end of there to (id of w)\n"
            f" end repeat\n"
            f" if (count of there) > 1 then\n"
            f"  set matching to {{}}\n"
            f"  repeat with n in there\n"
            f"   set its_title to ({name} of (first window whose id is (contents of n))) as text\n"
            f"   if its_title is not \"\" and {window_title} starts with its_title"
            f" then set end of matching to (contents of n)\n"
            f"  end repeat\n"
            f"  set there to matching\n"
            f" end if\n"
            f" if (count of there) is not 1 then return \"no\"\n"
            f" set URL of {tab} of (first window whose id is (item 1 of there)) to {address}\n"
            f" return \"ok\"\n"
            f"end tell")


def browser_scripting_kind(browser_path: str) -> str | None:
    """How this browser is scripted (data/fast.yaml: browser_scripting), or None."""
    try:
        from Foundation import NSBundle
        bundle_id = str(NSBundle.bundleWithPath_(browser_path).bundleIdentifier())
    except Exception:
        return None

    from ..fast import config

    return (config().get("browser_scripting") or {}).get(bundle_id)


def navigate_current_tab(browser_path: str, url: str, kind: str,
                         run: ScriptRunner | None = None) -> str | None:
    """Ask the browser to load `url` in its current tab, or return None when it could not."""
    script = _current_tab_script(browser_path, url, kind)
    if not script:
        return None
    process = _execute(run, script, CURRENT_TAB_TIMEOUT_IN_SECONDS)
    if process is None or process.returncode != 0:
        return None

    return "same tab"


def navigate_new_tab(browser_path: str, url: str, kind: str,
                     run: ScriptRunner | None = None) -> str | None:
    """Open `url` in a new tab of the browser's front window and read that tab's address back.

    Returns:
        The address the browser's front tab shows, or None when no new tab could be read back.
    """
    script = _new_tab_script(browser_path, url, kind)
    if not script:
        return None
    process = _execute(run, script, CURRENT_TAB_TIMEOUT_IN_SECONDS)
    if process is None or process.returncode != 0:
        return None

    address = (process.stdout or "").strip()

    return address or None


def is_chromium_loading(browser_path: str, run: ScriptRunner | None = None) -> bool:
    """Whether the browser's front window active tab is still loading."""
    try:
        application = _quoted(_application_name(browser_path))
    except ValueError:
        return False
    script = f"tell application {application} to get loading of active tab of front window"
    process = _execute(run, script, LOADING_TIMEOUT_IN_SECONDS)
    if process is None:
        return False

    return process.returncode == 0 and (process.stdout or "").strip() == "true"


def run_window_script(script: str, run: ScriptRunner | None = None) -> bool:
    """Run a browser window script; True only when it answered "ok"."""
    if not script.strip():
        return False
    process = _execute(run, script, WINDOW_SCRIPT_TIMEOUT_IN_SECONDS)
    if process is None:
        return False

    return process.returncode == 0 and (process.stdout or "").strip() == "ok"


def _current_tab_script(browser_path: str, url: str, kind: str) -> str:
    try:
        application = _quoted(_application_name(browser_path))
        quoted_url = _quoted(url)
    except ValueError:
        return ""
    if kind == "safari":
        return (f"tell application {application}\n if (count of windows) = 0 then\n"
                f" make new document with properties {{URL:{quoted_url}}}\n"
                f" else\n set URL of front document to {quoted_url}\n end if\n activate\nend tell")

    return (f"tell application {application}\n if (count of windows) = 0 then\n make new window\n end if\n"
            f" set URL of active tab of front window to {quoted_url}\n activate\nend tell")


def _new_tab_script(browser_path: str, url: str, kind: str) -> str:
    try:
        application = _quoted(_application_name(browser_path))
        quoted_url = _quoted(url)
    except ValueError:
        return ""
    read_back = _front_tab_script(kind)
    if kind == "safari":
        return (f"tell application {application}\n if (count of windows) = 0 then\n"
                f"  make new document with properties {{URL:{quoted_url}}}\n"
                f" else\n  set before_count to count of tabs of front window\n"
                f"  tell front window to set current tab to (make new tab with properties {{URL:{quoted_url}}})\n"
                f"  if (count of tabs of front window) <= before_count then return \"\"\n"
                f" end if\n set front_window to front window\n"
                f" activate\n{read_back}\nend tell")

    return (f"tell application {application}\n if (count of windows) = 0 then\n make new window\n end if\n"
            f" set front_window to front window\n set before_count to count of tabs of front_window\n"
            f" tell front_window to make new tab with properties {{URL:{quoted_url}}}\n"
            f" set active tab index of front_window to (count of tabs of front_window)\n"
            f" if (count of tabs of front_window) <= before_count then return \"\"\n"
            f" activate\n{read_back}\nend tell")


def _front_tab_script(kind: str) -> str:
    """The AppleScript that returns the front tab's address once the browser reports one."""
    tab = "current tab" if kind == "safari" else "active tab"

    return (f" repeat {NEW_TAB_READ_TRIES} times\n"
            f"  set front_address to URL of {tab} of front_window\n"
            f"  if front_address is not \"\" then return front_address\n"
            f"  delay {NEW_TAB_READ_PAUSE_IN_SECONDS}\n"
            f" end repeat\n"
            " return \"\"")


def _execute(run: ScriptRunner | None, script: str,
             timeout_in_seconds: int) -> ScriptProcess | None:
    runner = _run_script if run is None else run
    try:
        return runner(script, timeout_in_seconds)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def _run_script(script: str, timeout_in_seconds: int) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run([OSASCRIPT_PATH, "-e", script], capture_output=True, text=True,
                              timeout=timeout_in_seconds)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def _application_name(browser_path: str) -> str:
    return browser_path.rsplit("/", 1)[-1][:-4]


def _quoted(text: str) -> str:
    if any(unicodedata.category(character) in {"Cc", "Zl", "Zp"} for character in text):
        raise ValueError("AppleScript string literals cannot contain control characters")

    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
