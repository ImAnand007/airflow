"""Two macOS facts the runtime has to know but must never change behind the user's back.

`secure_input_active` asks Carbon whether secure event input is on (a password field holds
the keyboard), so the agent can refuse to type there. `period_substitution` turns the user's
"double space inserts a period" setting off while the agent types, and always puts the
original value back, even if the action fails.

Both take their system call through an injectable argument, so tests never load Carbon or run
`defaults`; importing this module touches neither.
"""
from __future__ import annotations

import ctypes
import subprocess
from contextlib import contextmanager

CARBON = "/System/Library/Frameworks/Carbon.framework/Carbon"
PERIOD_KEY = "NSAutomaticPeriodSubstitutionEnabled"


def secure_input_active(lib=None) -> bool:
    """True when macOS has secure event input on (usually a password field).

    False when it cannot be asked: not knowing is not a reason to block typing, and the
    confirmation gate already covers credentials by element.
    """
    try:
        if lib is None:
            lib = ctypes.cdll.LoadLibrary(CARBON)
        return bool(lib.IsSecureEventInputEnabled())
    except (OSError, AttributeError):
        return False


def _read(run) -> str | None:
    """The current value as `defaults read` prints it, or None when it cannot be read."""
    try:
        r = run(["defaults", "read", "-g", PERIOD_KEY], capture_output=True, text=True)
    except (OSError, subprocess.SubprocessError):
        return None
    if getattr(r, "returncode", 1) != 0:
        return None
    return (r.stdout or "").strip() or None


def _write(run, value: str) -> None:
    """Set the value, ignoring failures: restoring is best effort and must not mask a failure."""
    try:
        run(["defaults", "write", "-g", PERIOD_KEY, "-bool", value], capture_output=True, text=True)
    except (OSError, subprocess.SubprocessError):
        pass


@contextmanager
def period_substitution(run=subprocess.run):
    """Turn double-space-to-period off for the block, restoring the user's value on exit.

    If the setting is off or unreadable there is nothing to change, and the block runs as is.
    """
    original = _read(run)
    if original != "1":
        yield
        return
    _write(run, "0")
    try:
        yield
    finally:
        _write(run, original)
