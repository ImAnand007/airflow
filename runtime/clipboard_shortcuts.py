from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from functools import cache

from . import keys, lang, layout

_MODIFIER_ALIASES = {"command": "cmd", "option": "alt", "opt": "alt", "control": "ctrl"}
_KEY_ALIASES = {**_MODIFIER_ALIASES, "return": "enter", "backspace": "delete", "del": "delete"}
_MODIFIER_NAMES = frozenset(_MODIFIER_ALIASES.values()) | {"shift"}
_COMMAND_MODIFIERS = frozenset({"cmd"})
_MENU_SEPARATOR = re.compile(r"\s*>\s*")


def normalized_keys(combo: str) -> str:
    """Fold a combo to its modifiers and its key, wherever the key was written."""
    parts = [part for part in combo.lower().replace(" ", "").split("+") if part]
    if not parts:
        return ""

    names = [_KEY_ALIASES.get(part, part) for part in parts]
    key_index = max((index for index, name in enumerate(names) if name not in _MODIFIER_NAMES),
                    default=len(names) - 1)
    key = names[key_index]
    others = sorted({name for index, name in enumerate(names) if index != key_index})

    return "+".join(others + [key])


def _canonical_modifiers(modifiers: Iterable[str]) -> frozenset[str]:
    return frozenset(_MODIFIER_ALIASES.get(modifier, modifier) for modifier in modifiers)


def _resolve_literal_character(literal_keys: frozenset[str], character: str) -> layout.Stroke | None:
    if character in literal_keys:
        return layout.Stroke(layout.KEYCODES[character], ())

    return layout.resolve(character)


def is_command_shortcut(combo: str, literal_keys: frozenset[str]) -> bool:
    """Whether a combo resolves to Command plus one literal key on the active layout."""
    def resolve_character(character: str) -> layout.Stroke | None:
        return _resolve_literal_character(literal_keys, character)

    try:
        stroke = keys.resolve_combo(combo, keys.is_hardware_app(), resolve_character)
    except keys.KeyError_:
        return False

    keycodes = {layout.KEYCODES[key] for key in literal_keys}

    return _canonical_modifiers(stroke.modifiers) == _COMMAND_MODIFIERS and stroke.keycode in keycodes


def _normalize_label(text: str) -> str:
    visible = "".join(character for character in text if unicodedata.category(character) != "Cf")

    return lang.fold(" ".join(visible.split()))


@cache
def _labels(pack_key: str) -> frozenset[str]:
    labels: set[str] = set()
    for pack in lang.all_packs():
        for label in (pack.fast or {}).get(pack_key) or ():
            folded = _normalize_label(str(label))
            if folded:
                labels.add(folded)

    return frozenset(labels)


def matches_label(label: str, pack_key: str) -> bool:
    """Whether a label names a command whose folded translations are in a language pack key."""
    if not label.strip():
        return False

    command = _MENU_SEPARATOR.split(_normalize_label(label))[-1].strip()

    return command in _labels(pack_key)
