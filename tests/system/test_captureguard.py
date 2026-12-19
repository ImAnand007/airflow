from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from runtime import vision
from runtime.axtree import Element, Snapshot
from runtime.host import recognition

ROOT = Path(__file__).resolve().parent.parent.parent
_ISOLATED_CHECK = """
import sys
from runtime.host import recognition

class DeniedScreen:
    def is_denied(self) -> bool:
        return True

recognition.use_screen_access(DeniedScreen())
assert recognition.available() is False
assert recognition.window_of(1) is None
assert recognition.focused_frame(1) is None
assert recognition.window_numbered(1) is None
assert recognition.grab(1) == (None, None)
leaked = [name for name in ("Quartz", "ApplicationServices") if name in sys.modules]
if leaked:
    print(",".join(leaked))
    raise SystemExit(1)
"""


class _PermissiveScreen:
    def is_denied(self) -> bool:
        return False


def test_screen_permission_check_is_denied_in_tests() -> None:
    assert recognition.available() is False


def test_window_lookup_is_denied_in_tests() -> None:
    assert recognition.window_of(1) is None


def test_focused_frame_is_denied_in_tests() -> None:
    assert recognition.focused_frame(1) is None


def test_numbered_window_lookup_is_denied_in_tests() -> None:
    assert recognition.window_numbered(1) is None


def test_window_grab_is_denied_in_tests() -> None:
    assert recognition.grab(1) == (None, None)


def test_denied_screen_access_returns_without_loading_quartz() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _ISOLATED_CHECK],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout.strip() or result.stderr.strip()


def test_screen_access_guard_cannot_be_replaced_in_the_test_session() -> None:
    recognition.use_screen_access(_PermissiveScreen())

    assert recognition.available() is False


def test_explicitly_injected_grab_and_read_still_work() -> None:
    snapshot = Snapshot(app={"pid": 7}, elements=[Element(1, "AXButton", "button", "b0")])
    found = [("Draw", [0.25, 0.25, 0.5, 0.5])]

    added = vision.augment(
        snapshot,
        grab=lambda pid: (object(), [100.0, 200.0, 400.0, 300.0]),
        read=lambda image, *args: found,
        allowed=lambda: True,
    )

    assert added == 1
