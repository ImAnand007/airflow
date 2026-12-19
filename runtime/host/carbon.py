import ctypes
import ctypes.util


_MAXIMUM_UNITS = 4
_KEY_DOWN = 0


def _load_framework(name: str) -> ctypes.CDLL:
    location = ctypes.util.find_library(name)
    if not location:
        raise OSError(f'Missing keyboard framework: {name}')

    return ctypes.CDLL(location)


class CarbonKeyboard:
    def __init__(self) -> None:
        carbon = _load_framework('Carbon')
        core = _load_framework('CoreFoundation')
        carbon.TISCopyCurrentKeyboardInputSource.restype = ctypes.c_void_p
        carbon.TISGetInputSourceProperty.restype = ctypes.c_void_p
        carbon.TISGetInputSourceProperty.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
        carbon.LMGetKbdType.restype = ctypes.c_uint8
        carbon.UCKeyTranslate.restype = ctypes.c_int32
        carbon.UCKeyTranslate.argtypes = (
            ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint16, ctypes.c_uint32, ctypes.c_uint32,
            ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint16))
        core.CFDataGetBytePtr.restype = ctypes.c_void_p
        core.CFDataGetBytePtr.argtypes = (ctypes.c_void_p,)
        core.CFDataGetLength.restype = ctypes.c_long
        core.CFDataGetLength.argtypes = (ctypes.c_void_p,)
        core.CFRelease.argtypes = (ctypes.c_void_p,)
        core.CFRelease.restype = None

        self._carbon = carbon
        self._core = core
        self._property = ctypes.c_void_p.in_dll(carbon, 'kTISPropertyUnicodeKeyLayoutData')

    def copy_source(self) -> int | None:
        """Acquire the current input source."""
        return self._carbon.TISCopyCurrentKeyboardInputSource()

    def release(self, source: int) -> None:
        """Balance the source copy."""
        self._core.CFRelease(source)

    def read_layout(self, source: int) -> tuple[bytes, int] | None:
        """Copy borrowed layout bytes before releasing the source."""
        layout = self._carbon.TISGetInputSourceProperty(source, self._property)
        if not layout:
            return None

        address = self._core.CFDataGetBytePtr(layout)
        length = self._core.CFDataGetLength(layout)
        if not address or length <= 0:
            return None

        return ctypes.string_at(address, length), self._carbon.LMGetKbdType()

    def character(self, keyboard: tuple[bytes, int], code: int, modifiers: int) -> str:
        """Translate a standalone key, excluding dead keys."""
        layout, keyboard_type = keyboard
        dead_key = ctypes.c_uint32()
        length = ctypes.c_uint32()
        characters = (ctypes.c_uint16 * _MAXIMUM_UNITS)()
        status = self._carbon.UCKeyTranslate(
            layout, code, _KEY_DOWN, modifiers, keyboard_type, 0, ctypes.byref(dead_key),
            _MAXIMUM_UNITS, ctypes.byref(length), characters)
        if status:
            raise OSError(status, 'UCKeyTranslate failed')

        if dead_key.value or length.value != 1:
            return ''

        return chr(characters[0])
