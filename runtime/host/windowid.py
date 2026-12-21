from __future__ import annotations

import ctypes
import ctypes.util

_APPLICATION_SERVICES = "ApplicationServices"
_GET_WINDOW_SYMBOL = "_AXUIElementGetWindow"
_MISSING = object()

_WINDOW_FUNCTION: object = _MISSING


def window_id(accessibility: object, window: object) -> int | None:
    """The window manager's id of an accessibility window, or None when it cannot be resolved.

    An accessibility layer that can name the window's id answers for itself (a fake, or another
    platform); otherwise the macOS function that reads a window's CGWindowID is loaded on demand.
    A missing symbol or a failed call means the id is unknown.
    """
    ask = getattr(accessibility, "window_id", None)
    if callable(ask):
        return _as_identifier(ask(window))

    return _macos_window_id(window)


def _as_identifier(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None

    return value


def _macos_window_id(window: object) -> int | None:
    pointer = _pointer(window)
    if pointer is None:
        return None

    function = _window_function()
    if function is None:
        return None

    identifier = ctypes.c_uint32(0)
    try:
        error = function(ctypes.c_void_p(pointer), ctypes.byref(identifier))
    except (OSError, TypeError, ValueError):
        return None
    if error != 0:
        return None

    return _as_identifier(int(identifier.value))


def _pointer(window: object) -> int | None:
    try:
        import objc
    except ImportError:
        return None
    if not isinstance(window, objc.objc_object):
        return None

    return int(objc.pyobjc_id(window))


def _window_function() -> object | None:
    global _WINDOW_FUNCTION
    if _WINDOW_FUNCTION is _MISSING:
        _WINDOW_FUNCTION = _load_window_function()
    return _WINDOW_FUNCTION


def _load_window_function() -> object | None:
    location = ctypes.util.find_library(_APPLICATION_SERVICES)
    if not location:
        return None

    try:
        framework = ctypes.CDLL(location)
        function = getattr(framework, _GET_WINDOW_SYMBOL, None)
    except (AttributeError, OSError):
        return None
    if function is None:
        return None

    function.restype = ctypes.c_int
    function.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32))
    return function
