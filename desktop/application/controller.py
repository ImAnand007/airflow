"""What the menu bar does, written so it can be tested with no screen and no microphone.

The menu itself is a shell: everything that can be decided without AppKit lives here, and
`menubar.py` only turns `menu_model()` into `NSMenuItem`s and calls the methods below. The
brief for this slice asks for a menu bar item that starts and stops listening and shows what
state Freefall is in; the state machine, the wording and the choices are all in this file.

Two rules shape it:

- **Nothing starts until the user asks.** Building a `Controller` creates no service; the
  service is built by the injected `service_factory` on the first `start()`. Importing this
  module, or drawing a menu, can never open the microphone.
- **The service speaks from its own thread, AppKit reads on the main one.** Every field the
  service can change is written and read under one lock, and the menu is built from a snapshot,
  so a redraw during an event never sees a half-updated state.

`service_factory(lang=..., brain=..., on_event=..., activation=...)` returns an object with
`start()`, `stop()` and a `running` property, the contract of `runtime.service.Service`. The
activation settings (how Freefall is woken: a held key, a wake phrase, or always) come from a
`settings_store`, by default `runtime.activation`; that import happens on use, so this module
never needs it and a missing runtime still leaves a menu that draws. Everything the user reads
comes from `data/app.yaml`, keyed by interface language; this file holds no word a person sees.

The four macOS permissions Freefall needs are read through a `permissions` object with `status()`,
`request(name)` and `settings_url(name)`, by default `runtime.permissions` (imported on use for
the same reason). A missing permission becomes a grant line; a permission that cannot be read is
hidden; a healthy setup shows nothing. Accessibility is the one that gates the rest, so while it
is missing the Start line is disabled and the status line says so.
"""
from __future__ import annotations

import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STRINGS_PATH = os.path.join(ROOT, "data", "app.yaml")
FALLBACK_INTERFACE = "en"
# The values of a `state` event, in the order they happen.
STATES = ("idle", "listening", "thinking", "acting")
# The engine choices: a local model here, or the cloud planner.
ENGINES = ("auto", "mlx")      # automatic (the cloud by itself when a request needs it) or only on this Mac
# How Freefall is woken: while a key is held, after a wake phrase, or all the time. The values are
# the ones `runtime.activation.MODES` defines; they are repeated here because the menu has to
# offer them even when that module is missing (the store only reports the keys, not the modes).
ACTIVATION_MODES = ("hold", "wake", "always")
# One symbol per state. A glyph is not a word, so it is not part of the per-language table.
STATE_GLYPHS = {"idle": "○", "listening": "●", "thinking": "◐", "acting": "▶"}


def available_languages() -> list[str]:
    """`auto` plus the language packs that are on disk, in the packs' order.

    Reading the packs is the one thing here that can fail (a moved data directory); a menu must
    always draw, so a failure narrows the choices instead of raising.
    """
    try:
        from runtime import lang as L

        codes = list(L.available())
    except Exception:  # noqa: BLE001 - a broken data directory must not stop the menu
        codes = [FALLBACK_INTERFACE]
    return ["auto"] + [code for code in codes if code != "auto"]


@lru_cache(maxsize=1)
def load_strings() -> dict:
    """The menu text of `data/app.yaml`, keyed by interface language (`{}` if unreadable)."""
    try:
        with open(STRINGS_PATH, encoding="utf-8") as f:
            document = yaml.safe_load(f) or {}
    except (OSError, yaml.YAMLError):
        return {}
    table = document.get("strings")
    return table if isinstance(table, dict) else {}


def _base_code(tag: str) -> str:
    """The bare language of a locale tag: "es_AR.UTF-8" -> "es", "en-US" -> "en"."""
    return tag.replace("-", "_").split(".")[0].split("@")[0].split("_")[0].strip().lower()


def system_language() -> str | None:
    """The system language as a bare code, from the locale macOS passed to this process.

    A GUI app launched from the Finder has no locale variable, so `None` is a normal answer:
    the interface then falls back to English.
    """
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        raw = os.environ.get(var)
        if raw:
            code = _base_code(raw)
            if code:
                return code
    return None


def interface_language(preferred: str | None = None) -> str:
    """The code the menu is written in: the preferred language if there is a pack, else English."""
    codes = [code for code in available_languages() if code != "auto"]
    chosen = _base_code(preferred) if preferred else ""
    if chosen in codes:
        return chosen
    if FALLBACK_INTERFACE in codes:
        return FALLBACK_INTERFACE
    return codes[0] if codes else FALLBACK_INTERFACE


def _item(title: str, action: str | None = None, *, enabled: bool = False,
          checked: bool = False, group: str = "") -> dict:
    """One menu entry: what it says, what it does, and which block it belongs to."""
    return {"title": title, "enabled": enabled, "checked": checked, "action": action, "group": group}


@dataclass
class _FallbackSettings:
    """The activation settings used when `runtime.activation` cannot be imported.

    It mirrors the runtime's `Settings` so the service factory always gets the same shape, but
    with nothing to hold and no phrase to remember: listening always is the only safe default
    when there is no runtime to ask.
    """
    mode: str = "always"
    hold_key: str = ""
    wake: dict = field(default_factory=dict)


class _DefaultStore:
    """The store the controller builds when it is given none: `runtime.activation`, or a fallback.

    `runtime.activation` is imported on use and never at module import, so importing this module
    (or building a controller) does not need the runtime, and a runtime that is missing or broken
    still leaves a menu that draws. Its functions are the contract the other worker is writing:
    `load_settings`, `save_settings`, `key_names`, `key_label`.
    """

    def _module(self):
        try:
            from runtime import activation
        except Exception:  # noqa: BLE001 - a missing runtime must not stop the menu
            return None
        return activation

    def load(self) -> Any:
        module = self._module()
        return module.load_settings() if module is not None else _FallbackSettings()

    def save(self, settings: Any) -> None:
        module = self._module()
        if module is not None:
            module.save_settings(settings)

    def key_names(self) -> list[str]:
        module = self._module()
        return list(module.key_names()) if module is not None else []

    def key_label(self, name: str, lang: str) -> str:
        module = self._module()
        return module.key_label(name, lang) if module is not None else name


class Controller:
    """The state the menu shows and the actions it triggers, driven by one fake-able service.

    All the words come from `data/app.yaml`; the interface language is the system language when
    there is a pack for it, English otherwise. The service is built on the first `start()` and
    thrown away on `stop()`, so a restart after a language, engine or activation change always
    gets a service configured from scratch. The activation settings are read once at creation and
    written back through the same store when the user changes them.
    """

    def __init__(self, service_factory: Callable[..., Any], lang: str = "auto", brain: str = "auto",
                 preferred_language: str | None = None, strings: dict | None = None,
                 settings_store: Any = None, permissions: Any = None):
        self._factory = service_factory
        self.lang = lang
        self.brain = brain
        raw = preferred_language if preferred_language is not None else system_language()
        self.interface_lang = interface_language(raw)
        self._strings = strings if strings is not None else load_strings()
        self._store = settings_store if settings_store is not None else _DefaultStore()
        self.settings = self._store.load()
        self._permissions = permissions
        self._permissions_state: dict[str, bool | None] = {}
        self._lock = threading.RLock()
        self._service: Any = None
        self.state = "idle"
        self.last_transcript = ""
        self.last_transcript_lang = ""
        self.last_action = ""
        self.last_action_status = ""
        self.last_error = ""
        self.download: tuple[int, int] | None = None      # (bytes done, bytes in all) while models are being fetched
        self.refresh_permissions()

    # ------------------------------------------------------------------ state
    @property
    def running(self) -> bool:
        """True while a service is started and has not been stopped."""
        service = self._service
        return service is not None and bool(service.running)

    @property
    def glyph(self) -> str:
        """The status item's title: one symbol for what Freefall is doing (idle when stopped)."""
        return STATE_GLYPHS.get(self._shown_state(), STATE_GLYPHS["idle"])

    def _shown_state(self) -> str:
        with self._lock:
            return self.state if self.running else "idle"

    def memory_path(self) -> str:
        """The file the preferences memory lives in, the thing "memory" in the menu opens.

        The path is the runtime's own (`runtime.memory.default_path`), never a second copy of the
        rule here.
        """
        from runtime.memory import default_path

        return default_path()

    # ----------------------------------------------------------- permissions
    def _permission_source(self) -> Any:
        """The object that reads and asks for permissions: the one given, else `runtime.permissions`.

        The import happens here, not at module import, so a machine where the runtime is missing
        still draws a menu (with no permission lines). The object is remembered after the first
        look, so a menu redraw does not import or build it again.
        """
        if self._permissions is None:
            try:
                from runtime import permissions
            except Exception:  # noqa: BLE001 - a broken runtime must not stop the menu
                return None
            self._permissions = permissions
        return self._permissions

    def refresh_permissions(self) -> None:
        """Re-read the state of every permission. Never raises.

        macOS is the only authority on this and its answer changes while Freefall runs (the user
        grants a permission in System Settings), so the menu reads it again whenever it opens.
        A source that fails, or an answer that is not a dict, leaves the state empty, which the
        menu draws as "nothing to show".
        """
        state: dict[str, bool | None] = {}
        source = self._permission_source()
        if source is not None:
            try:
                raw = source.status()
            except Exception:  # noqa: BLE001 - a permission that cannot be read is unknown
                raw = {}
            if isinstance(raw, dict):
                state = {name: (None if value is None else bool(value)) for name, value in raw.items()}
        with self._lock:
            self._permissions_state = state

    def grant(self, name: str) -> str:
        """Ask macOS for `name` and return the System Settings pane the menu bar should open.

        The prompt macOS shows is asynchronous, so the state is read again on the way out; the URL
        is returned either way, since opening the pane by hand is the fallback when the prompt does
        not appear. Never raises: a broken source gives "".
        """
        source = self._permission_source()
        if source is not None:
            try:
                source.request(name)
            except Exception:  # noqa: BLE001 - asking must never break the menu
                pass
        self.refresh_permissions()
        if source is None:
            return ""
        try:
            return str(source.settings_url(name) or "")
        except Exception:  # noqa: BLE001 - a missing URL only means nothing to open
            return ""

    def _permission_names(self) -> tuple[str, ...]:
        """The permission names, in the order the menu shows them.

        The order is `runtime.permissions.NAMES`, not something on the injected object: the object
        only has to read and ask, and the menu still shows the four in a stable order when it is a
        fake. A runtime whose permissions module is missing gives no lines.
        """
        try:
            from runtime.permissions import NAMES
        except Exception:  # noqa: BLE001 - a broken runtime must not stop the menu
            return ()
        return tuple(NAMES)

    # ---------------------------------------------------------------- control
    def start(self) -> None:
        """Begin listening. A failure is remembered and shown in the menu, never raised."""
        with self._lock:
            if self.running:
                return
        try:
            service = self._factory(lang=self.lang, brain=self.brain, on_event=self.handle_event,
                                    activation=self.settings)
            service.start()
        except Exception as exc:  # noqa: BLE001 - the menu must survive a service that will not start
            with self._lock:
                self._service = None
                self.state = "idle"
                self.last_error = str(exc) or exc.__class__.__name__
            return
        with self._lock:
            self._service = service
            self.state = "listening"
            self.last_error = ""

    def stop(self) -> None:
        """Stop listening. The service is called outside the lock: it may join the thread that
        reports events, and that thread needs the lock to reach `handle_event`."""
        with self._lock:
            service, self._service = self._service, None
            self.state = "idle"
        if service is None:
            return
        try:
            service.stop()
        except Exception as exc:  # noqa: BLE001 - stopping a broken service is still a stop
            with self._lock:
                self.last_error = str(exc) or exc.__class__.__name__

    def toggle(self) -> None:
        """Start listening, or stop it when already listening: the one menu action."""
        if self.running:
            self.stop()
        else:
            self.start()

    def set_language(self, code: str) -> None:
        """Speak this language from now on; a running service is restarted to pick it up."""
        if code == self.lang or code not in available_languages():
            return
        self.lang = code
        if self.running:
            self._restart()

    def set_brain(self, name: str) -> None:
        """Decide with this engine from now on; a running service is restarted to pick it up."""
        if name == self.brain or name not in ENGINES:
            return
        self.brain = name
        try:                                          # the choice is kept: "auto" lets complex requests go to the cloud
            from runtime import cloud
            cloud.choose(name == "auto")
        except Exception:  # noqa: BLE001  a file that cannot be written does not stop the switch
            pass
        if self.running:
            self._restart()

    def set_activation(self, mode: str) -> None:
        """Be woken this way from now on; a running service is restarted to pick it up.

        An unknown mode is ignored, so a stale menu or a corrupted file cannot put Freefall in a
        state the runtime does not know.
        """
        if mode == self.settings.mode or mode not in ACTIVATION_MODES:
            return
        self.settings.mode = mode
        self._persist()
        if self.running:
            self._restart()

    def set_hold_key(self, name: str) -> None:
        """Hold this key to talk from now on; a running service is restarted to pick it up.

        Only a key the store offers is accepted, for the same reason an unknown mode is not.
        """
        if name == self.settings.hold_key or name not in self._store.key_names():
            return
        self.settings.hold_key = name
        self._persist()
        if self.running:
            self._restart()

    def _persist(self) -> None:
        """Write the settings back through the store. A store that cannot write must not stop the
        menu: the choice still holds for this session."""
        try:
            self._store.save(self.settings)
        except Exception:  # noqa: BLE001 - the menu must survive a store that will not write
            pass

    def _restart(self) -> None:
        self.stop()
        self.start()

    # ----------------------------------------------------------------- events
    def handle_event(self, kind: str, data: dict | None = None) -> None:
        """One event from the service's thread. Unknown kinds and unusable fields are ignored."""
        if not isinstance(data, dict):
            data = {}
        with self._lock:
            if kind == "state":
                value = data.get("value")
                if value in STATES:
                    self.state = value
            elif kind == "transcript":
                if isinstance(data.get("text"), str):
                    self.last_transcript = data["text"]
                if isinstance(data.get("lang"), str):
                    self.last_transcript_lang = data["lang"]
            elif kind == "action":
                if isinstance(data.get("line"), str):
                    self.last_action = data["line"]
                if isinstance(data.get("status"), str):
                    self.last_action_status = data["status"]
            elif kind == "download":
                done, total = data.get("done"), data.get("total")
                fetching = isinstance(done, int) and isinstance(total, int) and 0 <= done < total
                self.download = (done, total) if fetching else None
            elif kind == "error":
                message = data.get("message")
                if message:
                    self.last_error = str(message)

    # ------------------------------------------------------------------- menu
    def _text(self, stem: str, **fields: str) -> str:
        """The line named `stem` in the interface language, with its `{...}` fields filled in.

        The parameter is called `stem` and not `name` or `key` because some lines take those very
        fields (`grant` takes `{name}`, `status_hold` takes `{key}`).
        """
        table = self._strings.get(self.interface_lang)
        value = table.get(stem) if isinstance(table, dict) else None
        if not isinstance(value, str):
            fallback = self._strings.get(FALLBACK_INTERFACE) or {}
            value = fallback.get(stem) if isinstance(fallback, dict) else None
        if not isinstance(value, str):
            value = stem
        return value.format(**fields) if fields else value

    def _label(self, section: str, code: str) -> str:
        for lang in (self.interface_lang, FALLBACK_INTERFACE):
            table = self._strings.get(lang)
            section_table = table.get(section) if isinstance(table, dict) else None
            if isinstance(section_table, dict) and isinstance(section_table.get(code), str):
                return section_table[code]
        return code

    def _status_text(self, running: bool, state: str, mode: str, hold_key: str) -> str:
        """The status line: while Freefall is up and waiting, how to talk to it.

        "Waiting" is the idle or listening state: the service rests in `idle` between commands
        and in `listening` while it captures speech, and either way the useful thing to show is
        the way in. Hold and wake name that way; always keeps the plain listening word. Every
        other state (thinking, acting, and idle while stopped) keeps its own text.
        """
        if self.download is not None:
            done, total = self.download
            return self._text("status_download", percent=str(done * 100 // max(1, total)),
                              done=str(done // 1_000_000), total=str(total // 1_000_000))
        if running and state in ("idle", "listening"):
            if mode == "hold":
                key = self._store.key_label(hold_key, self.interface_lang)
                return self._text("status_hold", key=key)
            if mode == "wake":
                return self._text("status_wake")
            return self._text("status_listening")
        return self._text(f"status_{state}")

    def menu_model(self) -> list[dict]:
        """What the menu must show, top to bottom: `title`, `enabled`, `checked`, `action`, `group`.

        `action` is `None` for a line that is only information; otherwise it is a method to call
        (`toggle`, `open_memory`, `quit`) or one with its argument (`set_language:es`,
        `set_activation:hold`, `set_hold_key:right_option`, `set_brain:mlx`, `grant:microphone`).
        `group` is the block the line belongs to, which the menu bar draws as separators between
        blocks.

        The permissions block sits right after the status line: one `grant:<name>` line per
        permission known to be missing, nothing when they are all granted or cannot be read. While
        Accessibility is missing, Start is disabled and the status line says why.
        """
        with self._lock:
            running = self.running
            state = self.state if running else "idle"
            lang, brain = self.lang, self.brain
            heard, error = self.last_transcript, self.last_error
            mode, hold_key = self.settings.mode, self.settings.hold_key
            keys = list(self._store.key_names()) if mode == "hold" else []
            permissions = dict(self._permissions_state)

        access_missing = permissions.get("accessibility") is False
        status_text = self._text("status_permissions") if access_missing else \
            self._status_text(running, state, mode, hold_key)

        items = [_item(status_text, group="status")]
        for name in self._permission_names():
            if permissions.get(name) is False:
                items.append(_item(self._text("grant", name=self._label("permissions", name)),
                                   f"grant:{name}", enabled=True, group="permissions"))
        items += [
            _item(self._text("stop" if running else "start"), "toggle",
                  enabled=not access_missing, group="toggle"),
            _item(self._text("heard", text=heard) if heard else self._text("heard_nothing"), group="heard"),
        ]
        if error:
            items.append(_item(self._text("error", message=error), group="error"))
        for code in available_languages():
            items.append(_item(self._label("languages", code), f"set_language:{code}",
                               enabled=True, checked=code == lang, group="language"))
        for name in ACTIVATION_MODES:
            items.append(_item(self._label("activation", name), f"set_activation:{name}",
                               enabled=True, checked=name == mode, group="activation"))
        for name in keys:
            # The keys are indented under the modes: they only matter while "hold" is chosen.
            items.append(_item("  " + self._store.key_label(name, self.interface_lang),
                               f"set_hold_key:{name}", enabled=True, checked=name == hold_key,
                               group="activation"))
        for name in ENGINES:
            items.append(_item(self._label("engines", name), f"set_brain:{name}",
                               enabled=True, checked=name == brain, group="engine"))
        items.append(_item(self._text("memory"), "open_memory", enabled=True, group="memory"))
        items.append(_item(self._text("quit"), "quit", enabled=True, group="quit"))
        return items
