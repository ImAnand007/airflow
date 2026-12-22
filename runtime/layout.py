from __future__ import annotations

import sys
from collections.abc import Mapping
from functools import lru_cache
from itertools import product
from typing import NamedTuple, Protocol

from .host.carbon import CarbonKeyboard


class Stroke(NamedTuple):
    keycode: int
    modifiers: tuple[str, ...]


class KeyboardLayout(Protocol):
    def active_keymap(self) -> Mapping[str, Stroke]:
        """Read the current character map."""
        ...


class InputSources(Protocol):
    def copy_source(self) -> int | None:
        """Acquire the selected input source."""
        ...

    def read_layout(self, source: int) -> tuple[bytes, int] | None:
        """Copy layout bytes and keyboard type."""
        ...

    def release(self, source: int) -> None:
        """Release a copied input source."""
        ...

    def character(self, keyboard: tuple[bytes, int], code: int, modifiers: int) -> str:
        """Translate one physical key."""
        ...


KEYCODES = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12,
    "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23,
    "=": 24, "9": 25, "7": 26, "-": 27, "8": 28, "0": 29, "]": 30, "o": 31, "u": 32, "[": 33, "i": 34,
    "p": 35, "l": 37, "j": 38, "'": 39, "k": 40, ";": 41, "\\": 42, ",": 43, "/": 44, "n": 45, "m": 46,
    ".": 47, "`": 50,
    "enter": 36, "return": 36, "tab": 48, "space": 49, "delete": 51, "backspace": 51, "escape": 53,
    "esc": 53, "forwarddelete": 117, "home": 115, "end": 119, "pageup": 116, "pagedown": 121,
    "left": 123, "right": 124, "down": 125, "up": 126,
    "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101,
    "f10": 109, "f11": 103, "f12": 111,
}
SHIFTED = {"!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8", "(": "9", ")": "0",
            "_": "-", "+": "=", "{": "[", "}": "]", "|": "\\", ":": ";", '"': "'", "<": ",", ">": ".",
            "?": "/", "~": "`"}
# How a key is written where its own character would be misread, as in cmd+plus.
CHARACTER_NAMES = {"plus": "+", "equal": "=", "equals": "=", "minus": "-", "hyphen": "-", "comma": ",", "period": ".",
                   "dot": ".", "slash": "/", "backslash": "\\", "semicolon": ";", "quote": "'", "backtick": "`"}
_ACCENTED = {"á": ("e", "a"), "é": ("e", "e"), "í": ("e", "i"), "ó": ("e", "o"), "ú": ("e", "u"),
             "ñ": ("n", "n"), "ü": ("u", "u")}


def _us_strokes() -> dict[str, Stroke]:
    strokes = {name: Stroke(code, ()) for name, code in KEYCODES.items() if len(name) == 1}
    strokes[' '] = Stroke(KEYCODES['space'], ())
    for name, code in KEYCODES.items():
        if len(name) == 1 and name.isalpha():
            strokes[name.upper()] = Stroke(code, ('shift',))

    for shifted, base in SHIFTED.items():
        strokes[shifted] = Stroke(KEYCODES[base], ('shift',))

    return strokes


_US_STROKES = _us_strokes()
_FALLBACK_KEYMAP: Mapping[str, Stroke] = _US_STROKES
_SOURCE: KeyboardLayout | None = None
_SHIFT = 0x0200 >> 8
_OPTION = 0x0800 >> 8
_MODIFIER_ROWS = ((0, ()), (_SHIFT, ('shift',)), (_OPTION, ('alt',)), (_OPTION | _SHIFT, ('alt', 'shift')))
_PRINTABLE_KEYCODES = range(51)
MOVING_STROKES: Mapping[str, Stroke] = {"\n": Stroke(KEYCODES["enter"], ()), "\t": Stroke(KEYCODES["tab"], ())}


def phone_strokes(character: str) -> tuple[Stroke, ...]:
    """Translate a mirrored phone character using its US hardware keyboard."""
    if character in MOVING_STROKES:
        return (MOVING_STROKES[character],)

    lower = character.lower()
    if lower in _ACCENTED:
        accent, letter = _ACCENTED[lower]
        shift = ('shift',) if character != lower else ()

        return Stroke(KEYCODES[accent], ('alt',)), Stroke(KEYCODES[letter], shift)

    stroke = _US_STROKES.get(character)

    return (stroke,) if stroke else ()


def set_fallback(keymap: Mapping[str, Stroke]) -> None:
    """Set the compatibility map for platforms without Carbon."""
    global _FALLBACK_KEYMAP
    _FALLBACK_KEYMAP = keymap


def use(source: KeyboardLayout | None) -> None:
    """Select a layout provider or restore the system default."""
    global _SOURCE
    _SOURCE = source


def resolve(character: str) -> Stroke | None:
    """Resolve only keys the selected layout can produce."""
    source = _SOURCE if _SOURCE is not None else MAC_LAYOUT

    return source.active_keymap().get(character)


class MacKeyboardLayout:
    def __init__(self, sources: InputSources | None = None) -> None:
        self._sources = sources

    def active_keymap(self) -> Mapping[str, Stroke]:
        """Check the active source before reusing a translated layout."""
        if self._sources is None:
            if sys.platform != 'darwin':
                return _FALLBACK_KEYMAP
            self._sources = CarbonKeyboard()

        source = self._sources.copy_source()
        if not source:
            return {}

        try:
            keyboard = self._sources.read_layout(source)
        finally:
            self._sources.release(source)

        return self._translate(keyboard) if keyboard else {}

    @lru_cache(maxsize=2)
    def _translate(self, keyboard: tuple[bytes, int]) -> Mapping[str, Stroke]:
        assert self._sources is not None
        keymap: dict[str, Stroke] = {}

        for (state, modifiers), code in product(_MODIFIER_ROWS, _PRINTABLE_KEYCODES):
            character = self._sources.character(keyboard, code, state)
            if len(character) == 1 and character.isprintable():
                keymap.setdefault(character, Stroke(code, modifiers))

        return keymap


MAC_LAYOUT = MacKeyboardLayout()
