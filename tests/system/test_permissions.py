"""`runtime.permissions` with fake checks and askers: no AppKit, no Quartz, no real prompt.

Every system call the module makes is an argument, so the tests drive every branch, granted,
denied, cannot be known, raising, with fakes and never ask macOS anything. What the module does
over the real frameworks is thin and is listed as unverified in the slice's report.
"""
import subprocess
import sys
import types
from pathlib import Path

import pytest

from runtime import permissions

ROOT = Path(__file__).resolve().parent.parent.parent


# ----------------------------------------------------------------------- status
def test_status_reports_granted_denied_and_unknown():
    def boom():
        raise OSError("this permission cannot be read")

    state = permissions.status({
        "accessibility": lambda: True,
        "input_monitoring": lambda: False,
        "microphone": boom,
        # screen_recording is not in the table: nothing can be known about it
    })
    assert state == {"accessibility": True, "input_monitoring": False,
                     "microphone": None, "screen_recording": None}


def test_status_keeps_a_check_that_answers_none_and_coerces_the_rest():
    state = permissions.status({"microphone": lambda: None, "accessibility": lambda: 1})
    assert state["microphone"] is None
    assert state["accessibility"] is True             # a truthy answer is granted
    assert set(state) == set(permissions.NAMES)       # every name is always present


def test_status_defaults_to_the_real_checks():
    assert tuple(permissions.CHECKS) == permissions.NAMES
    assert tuple(permissions.ASKERS) == permissions.NAMES


def test_the_input_monitoring_check_treats_only_zero_as_granted(monkeypatch):
    class Lib:
        def __init__(self, answer: int):
            self.answer = answer

        def IOHIDCheckAccess(self, event: int) -> int:
            assert event == 1                          # listen-only
            return self.answer

    for answer, expected in ((0, True), (1, False), (2, False)):
        monkeypatch.setattr(permissions, "_iokit", lambda a=answer: Lib(a))
        assert permissions._input_monitoring_check() is expected


@pytest.mark.parametrize(
    ("authorization_status", "expected"),
    [
        (0, None),
        (1, False),
        (2, False),
        (3, True),
        (-1, None),
        (4, None),
    ],
)
def test_the_microphone_authorization_status_maps_to_granted_refused_or_unknown(
    authorization_status: int, expected: bool | None
):
    assert permissions._microphone_permission_state(authorization_status) is expected


def test_the_microphone_check_is_unknown_when_the_framework_is_missing(monkeypatch):
    monkeypatch.setitem(sys.modules, "AVFoundation", None)      # the wrapper is not installed ...
    monkeypatch.setitem(sys.modules, "objc", None)              # ... and neither is the bridge

    state = permissions.status({"microphone": permissions._microphone_check})

    assert state["microphone"] is None
    assert permissions.missing(state) == []


def test_without_the_wrapper_the_microphone_is_asked_about_through_the_systems_own_framework(monkeypatch):
    loaded = []

    class Device:
        @staticmethod
        def authorizationStatusForMediaType_(kind):
            return 3

    bridge = types.SimpleNamespace(loadBundle=lambda name, scope, bundle_path: loaded.append((name, bundle_path)),
                                   lookUpClass=lambda name: Device)
    monkeypatch.setitem(sys.modules, "AVFoundation", None)
    monkeypatch.setitem(sys.modules, "objc", bridge)

    assert permissions._microphone_check() is True
    assert loaded == [("AVFoundation", "/System/Library/Frameworks/AVFoundation.framework")]


# ---------------------------------------------------------------------- missing
def test_missing_lists_the_false_ones_in_names_order():
    state = {"accessibility": False, "input_monitoring": None,
             "microphone": True, "screen_recording": False}
    assert permissions.missing(state) == ["accessibility", "screen_recording"]
    assert permissions.missing({}) == []
    assert permissions.missing({"accessibility": True}) == []


# ---------------------------------------------------------------------- request
def test_request_calls_the_asker_for_the_name():
    called: list[str] = []
    permissions.request("screen_recording", {"screen_recording": lambda: called.append("screen")})
    assert called == ["screen"]


def test_request_never_raises():
    def boom():
        raise RuntimeError("no prompt for you")

    permissions.request("accessibility", {"accessibility": boom})    # a failing asker is silent
    permissions.request("input_monitoring", {})                      # no asker at all
    permissions.request("made_up", {"accessibility": boom})          # a name this module does not know


# ------------------------------------------------------------------ settings URL
def test_each_permission_points_at_its_system_settings_pane():
    prefix = "x-apple.systempreferences:com.apple.preference.security?"
    assert permissions.settings_url("accessibility") == prefix + "Privacy_Accessibility"
    assert permissions.settings_url("input_monitoring") == prefix + "Privacy_ListenEvent"
    assert permissions.settings_url("microphone") == prefix + "Privacy_Microphone"
    assert permissions.settings_url("screen_recording") == prefix + "Privacy_ScreenCapture"
    assert permissions.settings_url("made_up") == ""


# -------------------------------------------------------------------- no AppKit
def test_importing_permissions_needs_no_appkit_or_quartz():
    code = (
        "import sys, runtime.permissions;"
        "assert 'AppKit' not in sys.modules;"
        "assert 'Quartz' not in sys.modules;"
        "assert 'objc' not in sys.modules"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT),
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
