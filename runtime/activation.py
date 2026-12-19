"""How the user tells the agent "this is for you": a held key, a wake phrase or always listening.

Today the agent listens all the time, so a conversation nearby can become commands. This module
holds the three ways of opening a command, chosen by the user in the settings file:

- `hold` (the default): the agent listens only while one key is held down. A shortcut pressed
  while the key is held (a chord) cancels the command, so typing is never spoken at it.
- `wake`: the agent listens to everything but only takes a sentence that begins with a wake
  phrase ("che", "hey che", ...), and strips that phrase before the rest is read as a command.
- `always`: the agent listens to everything, as it does today.

Only `HoldKey.start` touches macOS, and it does so through a listen-only event tap installed on
its own thread, the way `runtime/stop.py` does it. Everything else is pure: the key state
machine is called by the tap's callback and directly by the tests, and the wake phrases are
plain text. Nothing here imports Quartz at import time, so importing the runtime stays cheap.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from dataclasses import dataclass, field

import yaml

from . import environment, support
from . import lang as L
from .holdstate import HoldPress

MODES = ("hold", "wake", "always")
DEFAULT_MODE = "hold"
DEFAULT_KEY = "right_option"
FILE_NAME = "settings.json"

ACTIVATION_FILE = os.path.join(L.ROOT, "data", "activation.yaml")
_KEYS: dict | None = None


# --------------------------------------------------------------------------- settings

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
            data = {**{k: v for k, v in old.items() if k not in data}, **data}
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


# --------------------------------------------------------------------------- the keys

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


class HoldKey:
    """One key, watched system-wide: it is down while the user speaks.

    `handle` is the whole state machine and is pure, so the tap's callback and the tests feed it
    the same three kinds of event. A modifier is read from the flags-changed event of its own
    keycode; an ordinary key from its key-down and key-up. Any other key going down while this
    one is held is a chord (the user is typing a shortcut), which the caller turns into a
    cancelled command. Events the agent posted itself are ignored so it never hears itself.
    """

    def __init__(self, name: str, on_down=None, on_up=None):
        keys = _keys()
        entry = keys.get(name)
        if entry is None:
            name = key_names()[0]
            entry = keys[name]
        self.name = name
        self.keycode = int(entry.get("keycode", 0))
        self.modifier = bool(entry.get("modifier", False))
        self.mask = int(entry.get("mask", 0))
        self.on_down = on_down
        self.on_up = on_up
        self.held = False
        self.chord = False
        self.ok = False
        self._press: HoldPress | None = None
        self._ready = threading.Event()
        self._unloop = None

    @property
    def current_press(self) -> HoldPress | None:
        """The cancellation state of the latest hold, when one has started."""
        return self._press

    def handle(self, kind: str, keycode: int, flags: int, ours: bool = False) -> None:
        """Feed one event. `kind` is "flags", "down" or "up"; `flags` is the event's flags."""
        if ours:
            return
        if kind == "down" and keycode != self.keycode:
            if self.held:
                self._mark_chord()
            return
        if self.modifier:
            if kind != "flags" or keycode != self.keycode:
                return
            self._change(bool(flags & self.mask))
        elif keycode == self.keycode and kind in ("down", "up"):
            self._change(kind == "down")

    def _mark_chord(self) -> None:
        self.chord = True
        if self._press is not None:
            self._press.cancel()

    def _change(self, down: bool) -> None:
        """Move to `down`, calling the callback once per transition; a repeat is not a change."""
        if down == self.held:
            return
        self.held = down
        if down:
            self.chord = False
            self._press = HoldPress()
            if self.on_down:
                self.on_down()
        elif self.on_up:
            self.on_up()

    def start(self, timeout: float = 2.0) -> bool:
        """Install the tap on a daemon thread. False when it cannot be created (no permission)."""
        threading.Thread(target=self._run, name="hold-key", daemon=True).start()
        self._ready.wait(timeout)
        return self.ok

    def stop(self) -> None:
        """End the tap's run loop. The thread is a daemon, so it can never outlive the process."""
        if self._unloop is not None:
            self._unloop()
            self._unloop = None

    def _run(self) -> None:
        import Quartz as Q
        from . import keys as _keys
        _keys.warm()

        from . import keys

        def cb(proxy, kind, event, refcon):
            keycode = int(Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventKeycode))
            flags = int(Q.CGEventGetFlags(event))
            ours = keys.is_ours(event)
            if kind == Q.kCGEventFlagsChanged:
                self.handle("flags", keycode, flags, ours)
            elif kind == Q.kCGEventKeyDown:
                self.handle("down", keycode, flags, ours)
            elif kind == Q.kCGEventKeyUp:
                self.handle("up", keycode, flags, ours)
            return event

        mask = (Q.CGEventMaskBit(Q.kCGEventFlagsChanged)
                | Q.CGEventMaskBit(Q.kCGEventKeyDown)
                | Q.CGEventMaskBit(Q.kCGEventKeyUp))
        tap = Q.CGEventTapCreate(Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap,
                                 Q.kCGEventTapOptionListenOnly, mask, cb, None)
        if tap is None:
            self._ready.set()
            return
        src = Q.CFMachPortCreateRunLoopSource(None, tap, 0)
        loop = Q.CFRunLoopGetCurrent()
        Q.CFRunLoopAddSource(loop, src, Q.kCFRunLoopCommonModes)
        Q.CGEventTapEnable(tap, True)
        self.ok = True
        self._unloop = lambda: Q.CFRunLoopStop(loop)
        self._ready.set()
        Q.CFRunLoopRun()


# --------------------------------------------------------------------------- the wake phrases

class Wake:
    """The wake phrase at the start of a sentence, and the command that follows it.

    The comparison is folded (`runtime/lang.fold`) so the recogniser's spelling and accents do
    not matter, but the command comes back with its original spelling, ready for the rules. A
    phrase has to end at a word boundary ("che" is not the wake in "chequeá"). Every language's
    phrases are tried whatever language was detected: on three words the detected language is
    often wrong, and the phrase is what tells us the sentence is for the agent at all.
    """

    def __init__(self, phrases: dict[str, list[str]] | None = None):
        source = _pack_wake() if phrases is None else phrases
        self._phrases = {str(k): [str(p) for p in v]
                         for k, v in (source or {}).items() if isinstance(v, list) and v}

    def strip(self, text: str, lang: str) -> str | None:
        """The command after the wake phrase, "" when only the phrase was heard, else None."""
        phrases = self._every_phrase()
        if not phrases:
            return None
        folded, where = _fold_with_map(text)
        start = next((i for i, c in enumerate(folded) if c.isalnum()), None)
        if start is None:
            return None
        for phrase in sorted(phrases, key=lambda p: len(L.fold(str(p)).strip()), reverse=True):
            folded_phrase = L.fold(str(phrase)).strip()
            if not folded_phrase:
                continue
            end = start + len(folded_phrase)
            if folded[start:end] != folded_phrase:
                continue
            if end < len(folded) and folded[end].isalnum():
                continue
            rest = text[where[end - 1] + 1:]
            cut = next((i for i, c in enumerate(rest) if c.isalnum()), len(rest))
            return rest[cut:]
        return None

    def _every_phrase(self) -> list[str]:
        out: list[str] = []
        for phrases in self._phrases.values():
            out.extend(p for p in phrases if p not in out)
        return out


def _fold_with_map(text: str) -> tuple[str, list[int]]:
    """The folded text and, for every folded character, the index it came from in `text`.

    Folding can change the number of characters ("á" -> "a"), so the map is what lets `strip`
    cut the original string after a phrase matched on the folded one.
    """
    chars: list[str] = []
    where: list[int] = []
    for i, ch in enumerate(text):
        for c in L.fold(ch):
            chars.append(c)
            where.append(i)
    return "".join(chars), where


def _pack_wake() -> dict[str, list[str]]:
    """Every pack's `wake` list. Read raw, because `LangPack` keeps only the fields it knows."""
    out: dict[str, list[str]] = {}
    for code in L.available():
        path = os.path.join(L.LANG_DIR, f"{code}.yaml")
        try:
            with open(path, encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
        except OSError:
            continue
        phrases = data.get("wake")
        if isinstance(phrases, list) and phrases:
            out[code] = [str(p) for p in phrases]
    return out


# --------------------------------------------------------------------------- the three modes

class Activation:
    """What the listening loop asks: is the agent open, was it cancelled, and what was said.

    It ties the settings to a key watcher and to the wake phrases. `start` installs the key
    watcher only in `hold` mode, and says False when it could not (no permission), so the caller
    can fall back to `always` rather than pretend the key works.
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
        whatever the key already called. Only a held key has a press."""
        if self.mode != "hold":
            return
        earlier = self._key.on_down

        def both() -> None:
            if earlier is not None:
                earlier()
            callback()

        self._key.on_down = both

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
        return text
