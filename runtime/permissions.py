"""The four macOS permissions Freefall needs, and how to ask for them.

The agent cannot listen without the Microphone, cannot read the screen without Screen Recording,
cannot hold a key to talk without Input Monitoring, and cannot drive another app without
Accessibility. A person starting Freefall for the first time has no way to know which are missing,
so the menu bar shows each permission, its state, and a way to grant it. This module is the thin
part that talks to macOS about exactly that; `desktop/application/controller.py` turns it into menu lines.

Why it is written this way:

- **Nothing is imported until it is used.** Importing this module must not import AppKit, Quartz,
  AVFoundation or IOKit, so every framework is imported inside the function that needs it and the
  IOKit C functions are reached through `ctypes`. A machine missing one of them still imports, and
  the missing permission is simply reported as unknown.
- **Every system call is an argument.** `status(checks)` and `request(name, askers)` take the table
  of functions to call, so the tests exercise every branch with fakes and never touch the real Mac.
- **A check never raises.** A permission that cannot be read is `None` ("cannot be known"), never
  an exception: the menu has to draw even when macOS will not answer.

`status` reports True (granted), False (missing) or None (cannot be known). The menu hides the
unknown ones and offers a grant line for the missing ones; a healthy setup shows nothing at all.
"""
from __future__ import annotations

from collections.abc import Callable

# The four permissions, in the order the menu shows them.
NAMES = ("accessibility", "input_monitoring", "microphone", "screen_recording")

# The System Settings pane for each one. macOS opens these through the `x-apple.systempreferences`
# scheme; they are the same URLs a person reaches by clicking through Privacy & Security.
_SETTINGS_PANES = {
    "accessibility": "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
    "input_monitoring": "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent",
    "microphone": "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone",
    "screen_recording": "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
}

# PyObjC has no IOKit binding in this project, so the two C functions below are reached with
# ctypes. The event type is `kIOHIDRequestTypeListenEvent`: a listen-only tap, which is all the
# "hold a key" watcher installs.
_IOKIT_PATH = "/System/Library/Frameworks/IOKit.framework/IOKit"
_LISTEN_EVENT = 1

_AUTHORIZATION_RESTRICTED = 1
_AUTHORIZATION_DENIED = 2
_AUTHORIZATION_AUTHORIZED = 3
_REFUSED_AUTHORIZATION_STATES = (_AUTHORIZATION_RESTRICTED, _AUTHORIZATION_DENIED)


def _iokit():
    """The IOKit library with its two access functions declared (loaded on each call).

    Loading here instead of at import keeps importing this module free of any system library, and
    a machine without IOKit fails inside `status`/`request` where the failure is already handled.
    """
    import ctypes

    lib = ctypes.CDLL(_IOKIT_PATH)
    lib.IOHIDCheckAccess.argtypes = [ctypes.c_int]
    lib.IOHIDCheckAccess.restype = ctypes.c_int
    lib.IOHIDRequestAccess.argtypes = [ctypes.c_int]
    lib.IOHIDRequestAccess.restype = ctypes.c_bool
    return lib


# --------------------------------------------------------------------------- the real checks

def _accessibility_check() -> bool:
    """Whether this process may drive other apps (`AXIsProcessTrusted`)."""
    import ApplicationServices

    return bool(ApplicationServices.AXIsProcessTrusted())


def _screen_recording_check() -> bool:
    """Whether this process may look at the screen (`CGPreflightScreenCaptureAccess`)."""
    import Quartz

    return bool(Quartz.CGPreflightScreenCaptureAccess())


def _input_monitoring_check() -> bool:
    """Whether this process may watch the keyboard and mouse (`IOHIDCheckAccess`).

    0 is granted, 1 is denied and 2 is "not decided yet"; only 0 is a yes, so a permission the
    user has not answered still needs granting.
    """
    return _iokit().IOHIDCheckAccess(_LISTEN_EVENT) == 0


def _microphone_permission_state(authorization_status: int) -> bool | None:
    """Map an `AVAuthorizationStatus` code to granted, refused or unknown.

    Args:
        authorization_status: Raw value from macOS: 0 not asked, 1 restricted, 2 denied, 3 granted.

    Returns:
        True when granted, False when refused, and None when not asked yet or unknown.
    """
    if authorization_status == _AUTHORIZATION_AUTHORIZED:
        return True
    if authorization_status in _REFUSED_AUTHORIZATION_STATES:
        return False
    return None


def _microphone_check() -> bool | None:
    """Whether this process may record (`AVCaptureDevice.authorizationStatusForMediaType_`).

    The media type is the four-character code "soun". A first-time user who has not been asked
    yet is unknown rather than missing, so no menu sends them to Settings before macOS asks. When
    the class cannot be reached at all nothing is known, which `status` reports as None.
    """
    authorization_status = _capture_device().authorizationStatusForMediaType_("soun")
    return _microphone_permission_state(authorization_status)


def _capture_device():
    """The system's capture device class: from the AVFoundation wrapper when it is installed, else
    straight from the system's framework. The packaged runtime ships no wrapper, and without this
    the app's menu showed the microphone as missing after the person had allowed it."""
    try:
        import AVFoundation
        return AVFoundation.AVCaptureDevice
    except ImportError:
        import objc
        objc.loadBundle("AVFoundation", {}, bundle_path="/System/Library/Frameworks/AVFoundation.framework")
        return objc.lookUpClass("AVCaptureDevice")


# The table `status` uses when it is given none: the real checks, one per permission.
CHECKS: dict[str, Callable[[], bool | None]] = {
    "accessibility": _accessibility_check,
    "input_monitoring": _input_monitoring_check,
    "microphone": _microphone_check,
    "screen_recording": _screen_recording_check,
}


# ------------------------------------------------------------------------ the real prompts

def _accessibility_ask() -> None:
    """Ask macOS to show its Accessibility prompt (`AXIsProcessTrustedWithOptions`)."""
    import ApplicationServices

    ApplicationServices.AXIsProcessTrustedWithOptions({"AXTrustedCheckOptionPrompt": True})


def _screen_recording_ask() -> None:
    """Ask macOS to show its Screen Recording prompt (`CGRequestScreenCaptureAccess`)."""
    import Quartz

    Quartz.CGRequestScreenCaptureAccess()


def _input_monitoring_ask() -> None:
    """Ask macOS to show its Input Monitoring prompt (`IOHIDRequestAccess`)."""
    _iokit().IOHIDRequestAccess(_LISTEN_EVENT)


def _microphone_ask() -> None:
    """Nothing to ask from here: the app asks for the microphone, and macOS grants it to the app.

    A grant line for it only opens the settings pane.
    """
    return None


# The table `request` uses when it is given none. The microphone has an asker that does nothing,
# so every name has an entry and a caller never has to special-case it.
ASKERS: dict[str, Callable[[], None]] = {
    "accessibility": _accessibility_ask,
    "input_monitoring": _input_monitoring_ask,
    "microphone": _microphone_ask,
    "screen_recording": _screen_recording_ask,
}


# ------------------------------------------------------------------------------ the interface

def status(checks: dict | None = None) -> dict[str, bool | None]:
    """The state of every permission: True granted, False missing, None cannot be known.

    Every name of `NAMES` is present. A check that raises, or one that is not in the table, gives
    None for its name; a check that answers None keeps it. `checks` defaults to the real checks,
    which is how the tests run every branch without touching the Mac.
    """
    table = checks if checks is not None else CHECKS
    state: dict[str, bool | None] = {}
    for name in NAMES:
        check = table.get(name)
        if check is None:
            state[name] = None
            continue
        try:
            answer = check()
        except Exception:  # noqa: BLE001 - a permission that cannot be read is unknown, not fatal
            state[name] = None
            continue
        state[name] = None if answer is None else bool(answer)
    return state


def request(name: str, askers: dict | None = None) -> None:
    """Ask macOS for `name`, showing its own prompt. Never raises.

    A name with no asker, and an asker that fails, are both silent: the menu also opens the
    settings pane, so a prompt that will not appear is not the end of the road.
    """
    table = askers if askers is not None else ASKERS
    ask = table.get(name)
    if ask is None:
        return
    try:
        ask()
    except Exception:  # noqa: BLE001 - asking must never break the menu
        return


def settings_url(name: str) -> str:
    """The System Settings pane for `name`, or "" for a name this module does not know."""
    return _SETTINGS_PANES.get(name, "")


def missing(state: dict) -> list[str]:
    """The permissions known to be missing (False) in `state`, in `NAMES` order.

    Unknown (None) and granted (True) names are left out: the menu offers a grant line only for
    what is definitely missing.
    """
    return [name for name in NAMES if state.get(name) is False]
