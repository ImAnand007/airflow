from __future__ import annotations

import ctypes
from typing import Protocol

MUI_LANGUAGE_NAME = 0x00000008


class ReadLanguages(Protocol):
    def __call__(self, flags: int, buffer: ctypes.Array | None, size: ctypes.c_uint32) -> int:
        """Fill `buffer` and `size` from GetUserPreferredUILanguages, returning nonzero on success."""
        ...


def user_preferred_languages(read: ReadLanguages | None = None) -> list[str]:
    """The Windows user's preferred UI language tags, in their own order.

    Args:
        read: The native call, injected in tests; the real Win32 call when omitted.

    Returns:
        The language tags, or an empty list when the call is unavailable or fails.
    """
    try:
        return _read_tags(read or _native_read_languages())
    except (OSError, AttributeError):
        return []


def _read_tags(read: ReadLanguages) -> list[str]:
    size = ctypes.c_uint32(0)
    if not read(MUI_LANGUAGE_NAME, None, size):
        return []

    buffer = ctypes.create_unicode_buffer(size.value)
    if not read(MUI_LANGUAGE_NAME, buffer, size):
        return []

    return _split_multi_string(ctypes.wstring_at(buffer, size.value))


def _split_multi_string(text: str) -> list[str]:
    if not text:
        return []

    return [tag for tag in text.split("\x00") if tag]


def _native_read_languages() -> ReadLanguages:
    function = ctypes.windll.kernel32.GetUserPreferredUILanguages
    function.argtypes = (ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.c_wchar_p,
                         ctypes.POINTER(ctypes.c_uint32))
    function.restype = ctypes.c_int

    def read(flags: int, buffer: ctypes.Array | None, size: ctypes.c_uint32) -> int:
        count = ctypes.c_uint32()
        return function(flags, ctypes.byref(count), buffer, ctypes.byref(size))

    return read
