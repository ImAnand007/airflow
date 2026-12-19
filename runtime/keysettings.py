from __future__ import annotations

import os

import yaml

from . import lang as L

DEFAULT_KEY = "right_option"
ACTIVATION_FILE = os.path.join(L.ROOT, "data", "activation.yaml")
_KEYS: dict | None = None


def _keys() -> dict:
    """data/activation.yaml (key name -> its keycode, modifier flag and label), read once."""
    global _KEYS
    if _KEYS is None:
        with open(ACTIVATION_FILE, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        _KEYS = data.get("keys") or {}
    return _KEYS


def _key_names_or_default() -> list[str]:
    """The key names, or just the default when the data file cannot be read."""
    try:
        names = key_names()
    except OSError:
        return [DEFAULT_KEY]
    return names or [DEFAULT_KEY]


def key_names() -> list[str]:
    """The keys that can be held, in the order of the data file: the default first."""
    return list(_keys())


def key_label(name: str, lang: str) -> str:
    """How the key is shown to the user in `lang` ("⌥ derecha", "right ⌥")."""
    entry = _keys().get(name) or {}
    labels = entry.get("label") or {}
    return str(labels.get(lang) or labels.get("en") or name)
