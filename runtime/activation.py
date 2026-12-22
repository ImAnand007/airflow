"""How the user tells the agent "this is for you": a held key, a wake phrase or always listening.

Today the agent listens all the time, so a conversation nearby can become commands. This module
holds the three ways of opening a command, chosen by the user in the settings file:

- `hold` (the default): the agent listens only while one key is held down. A shortcut pressed
  while the key is held (a chord) cancels the command, so typing is never spoken at it.
- `wake`: the agent listens to everything but only takes a sentence that begins with a wake
  phrase ("che", "hey che", ...), and strips that phrase before the rest is read as a command.
- `always`: the agent listens to everything, as it does today.

Only `HoldKey.start` touches macOS, through the listen-only tap bridge in `runtime/host/hold.py`
installed on its own thread, the way `runtime/stop.py` does it. Everything else is pure: the key
state machine is called by the tap's callback and directly by the tests, and the wake phrases are
plain text. Nothing here imports Quartz at import time, so importing the runtime stays cheap.
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field

from . import environment, support
from .holdkey import HoldKey
from .holdstate import HoldPress
from .keysettings import (
    ACTIVATION_FILE,
    DEFAULT_KEY,
    _key_names_or_default,
    _keys,
    key_label,
    key_names,
)
from .wake import Wake, _fold_with_map, _pack_wake

__all__ = [
    "ACTIVATION_FILE",
    "AGENT_MODE_KEY",
    "Activation",
    "DEFAULT_KEY",
    "DEFAULT_MODE",
    "FILE_NAME",
    "HoldKey",
    "MODES",
    "Settings",
    "Wake",
    "_fold_with_map",
    "_key_names_or_default",
    "_keys",
    "_pack_wake",
    "key_label",
    "key_names",
    "load_settings",
    "save_settings",
    "settings_path",
]

MODES = ("hold", "wake", "always")
DEFAULT_MODE = "hold"
AGENT_MODE_KEY = "agent_mode"
FILE_NAME = "settings.json"


@dataclass
class Settings:
    """What the user chose: the mode, the key to hold, and optional wake phrases per language.

    `wake` is empty by default, which means "use every language pack's phrases". When it holds
    phrases, they replace the packs' (see `Activation`).
    """

    mode: str = DEFAULT_MODE
    hold_key: str = DEFAULT_KEY
    wake: dict = field(default_factory=dict)


def settings_path() -> str:
    """Where the settings live: `FREEFALL_SETTINGS`, else the app-support file."""
    chosen = environment.variable("SETTINGS")

    return os.path.expanduser(chosen) if chosen else support.user_file(FILE_NAME)


def load_settings(path: str | None = None) -> Settings:
    """The settings at `path`, or the defaults.

    A missing or broken file, or a value the runtime does not know, gives the defaults instead
    of an error: the agent must start even when its file was hand-edited or removed.
    """
    chosen = path or settings_path()
    try:
        with open(chosen, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return Settings()
    if not isinstance(data, dict):
        return Settings()
    mode = data.get("mode")
    if mode not in MODES:
        mode = DEFAULT_MODE
    names = _key_names_or_default()
    hold_key = data.get("hold_key")
    if hold_key not in names:
        hold_key = names[0]
    wake = data.get("wake")
    if isinstance(wake, dict):
        wake = {str(k): [str(p) for p in v] for k, v in wake.items() if isinstance(v, list) and v}
    else:
        wake = {}
    return Settings(mode=mode, hold_key=hold_key, wake=wake)


def save_settings(settings: Settings, path: str | None = None) -> None:
    """Write the settings at `path`, creating the folder.

    It writes to a temporary file in the same folder and renames it over the target, so a crash
    never leaves a half-written file that the next load would read as the defaults.
    """
    chosen = path or settings_path()
    folder = os.path.dirname(os.path.abspath(chosen))
    os.makedirs(folder, exist_ok=True)
    data = {"mode": settings.mode, "hold_key": settings.hold_key, "wake": settings.wake}
    try:                                              # what other parts keep in the same file stays (runtime/cloud.py)
        with open(chosen, encoding="utf-8") as f:
            old = json.load(f)
        if isinstance(old, dict):
            kept = _with_migrated_agent_mode(old)
            data = {**{k: v for k, v in kept.items() if k not in data}, **data}
    except (OSError, ValueError):
        pass
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".settings-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")
        os.replace(tmp, chosen)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _with_migrated_agent_mode(old: dict) -> dict:
    """Return the saved keys, moving an older build's agent mode to its own key.

    An older build saved the agent's `act`/`guide` choice under `mode`, the same key the
    activation uses, so it would be dropped when this file is written again.
    """
    legacy = old.get("mode")
    if AGENT_MODE_KEY in old or legacy is None or legacy in MODES:
        return old

    return {**old, AGENT_MODE_KEY: legacy}


class Activation:
    """What the listening loop asks: is the agent open, was it cancelled, and what was said.

    It ties the settings to a key watcher and to the wake phrases. `start` installs the key
    watcher only in `hold` mode, and says False when it could not install or the tap was lost;
    the caller must refuse to listen, never fall back to always.
    """

    def __init__(self, settings: Settings | None = None, key: HoldKey | None = None,
                 wake: Wake | None = None):
        settings = settings or Settings()
        self.settings = settings
        self.mode = settings.mode if settings.mode in MODES else DEFAULT_MODE
        self._key = key if key is not None else HoldKey(settings.hold_key)
        if settings.wake:
            self._wake = Wake(settings.wake)
        elif wake is not None:
            self._wake = wake
        else:
            self._wake = Wake()

    def start(self) -> bool:
        if self.mode == "hold":
            return self._key.start()
        return True

    def stop(self) -> None:
        if self.mode == "hold":
            self._key.stop()

    def on_press(self, callback) -> None:
        """Call `callback` each time the key to talk goes down, on the key watcher's thread, after
        whatever the key already called. Only a held key has a press. The callback must not
        block or do OS work."""
        if self.mode != "hold":
            return
        self._chain_key_callback("on_down", callback)

    def on_release(self, callback) -> None:
        """Call `callback` each time the key to talk goes up, on the key watcher's thread, after
        whatever the key already called. Only a held key has a release. The callback must not
        block or do OS work."""
        if self.mode != "hold":
            return
        self._chain_key_callback("on_up", callback)

    def _chain_key_callback(self, attribute: str, callback) -> None:
        earlier = getattr(self._key, attribute, None)

        def both() -> None:
            if earlier is not None:
                earlier()
            callback()

        setattr(self._key, attribute, both)

    @property
    def lost(self) -> bool:
        """True when the held key tap was permanently lost after it was installed."""
        if self.mode != "hold":
            return False
        return bool(getattr(self._key, "lost", False))

    @property
    def open(self) -> bool:
        """True when the agent should be reading speech right now."""
        return self._key.held if self.mode == "hold" else True

    @property
    def cancelled(self) -> bool:
        """True when a chord during the current press says this was a shortcut, not speech."""
        return self._key.chord if self.mode == "hold" else False

    @property
    def current_press(self) -> HoldPress | None:
        """The cancellation state for the current press, when the key reports one."""
        if self.mode != "hold":
            return None
        press = getattr(self._key, "current_press", None)
        return press if isinstance(press, HoldPress) else None

    @property
    def keycode(self) -> int | None:
        """The key that is held to talk, in hold mode: it is not the user taking the Mac back."""
        return self._key.keycode if self.mode == "hold" else None

    def text(self, text: str, lang: str) -> str | None:
        """The command to act on: the text after the wake phrase, or None when it is not one."""
        if self.mode == "wake":
            return self._wake.strip(text, lang)
        return self._wake.without_address(text) if self.mode == "hold" else text
