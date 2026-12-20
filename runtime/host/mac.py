"""The macOS host: one lazy adapter per protocol of `runtime/host/base.py`.

Load frameworks and create the accessibility reader only on demand so constructing a host
does not touch the Mac. Adapters normalize platform responses before returning them.
"""
from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from typing import Any

from ..realtime.schema import AudioOut, Speaker
from . import pointer
from .base import (Apps, Audio, Browser, Clipboard, Guards, Input, Permissions, Pixels,
                   ScreenReader, Secrets, Voice)
from .clipboard import MacClipboard
from .levels import UI_LEVEL


class _MacScreenReader:
    """`ScreenReader` over `runtime/axtree.py`'s reader (`vendor/opendive/mac/ax.py`)."""

    def __init__(self, reader: Any = None):
        self._reader = reader

    def _r(self) -> Any:
        if self._reader is None:
            from ..axtree import make_reader
            self._reader = make_reader()
        return self._reader

    @property
    def ax(self) -> Any:
        """The underlying AX layer. Not part of the protocol: `runtime/context.py` still takes
        a reader with `.ax`, and this is what lets it be handed a `ScreenReader`."""
        return self._r().ax

    def front(self) -> dict | None:
        return self._r().front()

    def window(self, pid: int, limits: Any = None) -> tuple[dict, dict]:
        return self._r().window(pid, limits)

    def menu_tree(self, pid: int, limits: Any = None) -> tuple[dict | None, dict]:
        return self._r().menu_tree(pid, limits)

    def attrs(self, handle: Any, names: Sequence[str]) -> dict:
        return self._r().ax.attrs(handle, names)

    def set_attr(self, handle: Any, name: str, value: Any) -> int | str:
        return self._r().ax.set_attr(handle, name, value)

    def attr_raw(self, handle: Any, name: str) -> Any:
        return self._r().ax.attr_raw(handle, name)

    def app_element(self, pid: int) -> Any:
        return self._r().ax.app_element(pid)

    def element_at(self, pid: int, x: float, y: float) -> Any | None:
        """`AXUIElementCopyElementAtPosition`, whose pyobjc result is (error, element)."""
        if isinstance(pid, bool) or not isinstance(pid, int):
            return None

        accessibility = self._r().ax

        try:
            error, element = accessibility.AS.AXUIElementCopyElementAtPosition(
                accessibility.app_element(pid), float(x), float(y), None)
        except Exception:  # noqa: BLE001  a failed platform hit test means no element
            return None

        if error != 0 or element is None:
            return None

        try:
            owner = accessibility.pid_of(element)
        except Exception:  # noqa: BLE001  an owner that cannot be read cannot be trusted
            return None

        if isinstance(owner, bool) or not isinstance(owner, int) or owner != pid:
            return None

        return element

    def perform(self, handle: Any, action: str) -> int:
        """`AXUIElementPerformAction`; pyobjc reports some calls as (error, result)."""
        err = self._r().ax.AS.AXUIElementPerformAction(handle, action)
        return int(err[0] if isinstance(err, tuple) else err)

    def set_app_flag(self, pid: int, flag: str, value: bool) -> Any:
        return self._r().set_app_flag(pid, flag, value)

    def pump(self, seconds: float = 0.05) -> None:
        self._r().pump(seconds)

    def trusted(self) -> bool:
        return self._r().trusted()

    def prompt_trust(self) -> bool:
        return self._r().prompt_trust()


class _MacInput:
    def __init__(self, keys_backend: Any = None) -> None:
        self._keys_backend = keys_backend

    def _keys(self) -> Any:
        if self._keys_backend is None:
            from .. import keys
            self._keys_backend = keys
        return self._keys_backend

    def press(self, combo: str, should_stop: Callable[[], bool] | None = None) -> None:
        self._keys().press(combo)

    def type_text(self, text: str, should_stop: Callable[[], bool] | None = None) -> bool:
        return self._keys().type_text(text, should_stop=should_stop)

    def click(self, x: float, y: float, count: int = 1, should_stop: Callable[[], bool] | None = None,
              button: str = "left", settle_s: float = 0.04) -> bool:
        return self._keys().click(x, y, count, should_stop=should_stop, button=button, settle_s=settle_s)

    def glide_to(self, x: float, y: float, ms: int = 180,
                 should_stop: Callable[[], bool] | None = None) -> bool:
        return self._keys().glide_to(x, y, ms, should_stop=should_stop)

    def drag(self, x1: float, y1: float, x2: float, y2: float, ms: int = 350,
             should_stop: Callable[[], bool] | None = None) -> bool:
        return self._keys().drag(x1, y1, x2, y2, ms, should_stop=should_stop)

    def wheel(self, dy: float, should_stop: Callable[[], bool] | None = None) -> None:
        from ..scroll import _QuartzEvents
        _QuartzEvents().wheel(dy)

    def pointer_position(self) -> tuple[float, float]:
        return self._keys().pointer_position()

    def release_modifiers(self) -> None:
        self._keys().release_modifiers()


class _MacApps:
    """`Apps` over `runtime/apps.py` and the macOS launch services."""

    def index(self) -> dict[str, str]:
        from ..apps import index
        return index()

    def resolve(self, name: str, cutoff: float = 0.72, prefix: bool = True) -> tuple[str, str] | None:
        from ..apps import resolve
        return resolve(name, cutoff, prefix)

    def launch(self, path: str) -> bool:
        """`open -a`, the same call `runtime/executor.py` makes to start an app."""
        try:
            r = subprocess.run(["/usr/bin/open", "-a", path], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return False
        return r.returncode == 0

    def is_browser(self, path: str) -> bool:
        from ..apps import is_browser
        return is_browser(path)

    def default_browser(self) -> str | None:
        """The default browser's bundle path, or None when macOS cannot say."""
        try:
            from AppKit import NSWorkspace
            from Foundation import NSURL
            address = NSURL.URLWithString_("https://example.com")
            application = NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(address)
            return str(application.path()) if application is not None else None
        except Exception:  # noqa: BLE001  no browser lookup is never fatal
            return None


class _MacBrowser:
    """`Browser` over `runtime/executor.py` (navigate) and `runtime/context.py` (front_url)."""

    def navigate(self, browser_path: str, url: str) -> str | None:
        # `Executor._navigate` does not use its instance; calling it unbound keeps the one
        # macOS implementation of "load this URL in the open tab" in a single place.
        from ..executor import Executor
        return Executor._navigate(None, browser_path, url)

    def front_url(self, reader: ScreenReader) -> str | None:
        from ..context import front_url
        return front_url(reader)


class _MacGuards:
    """`Guards` over `runtime/stop.py`, `runtime/takeover.py`, `runtime/activation.py` and
    `runtime/secure.py`."""

    def escape_watcher(self, stop: Any, window_s: float = 0.45,
                       on_stop: Callable[[], None] | None = None) -> Any:
        from ..stop import EscapeWatcher
        return EscapeWatcher(stop, window_s, on_stop)

    def takeover_watcher(self, stop: Any, on_takeover: Callable[[str], None] | None = None) -> Any:
        from ..takeover import TakeoverWatcher
        return TakeoverWatcher(stop, on_takeover)

    def hold_key(self, name: str, on_down: Callable[[], None] | None = None,
                 on_up: Callable[[], None] | None = None) -> Any:
        from ..activation import HoldKey
        return HoldKey(name, on_down, on_up)

    def secure_input_active(self) -> bool:
        from ..secure import secure_input_active
        return secure_input_active()


class _MacPixels:
    def available(self) -> bool:
        from .recognition import available
        return available()

    def window_of(self, pid: int) -> tuple[int, list[float]] | None:
        from .recognition import window_of
        return window_of(pid)

    def grab(self, pid: int) -> tuple[Any, list[float] | None]:
        from .recognition import grab
        return grab(pid)

    def grab_window(self, window_number: int) -> object | None:
        """Capture the verified window without resolving focus again."""
        try:
            import Quartz
            from ..pixels import grab_window
        except ImportError:
            return None
        return grab_window(window_number, Quartz)

    def read_text(self, image: Any, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                  max_words_per_line: int = 8, level: str = UI_LEVEL) -> list[tuple[str, list[float]]]:
        from .recognition import read_text
        return read_text(image, languages, min_confidence, max_words_per_line, level)

    def recognize_lines(self, encoded: bytes) -> list[tuple[str, list[float]]]:
        from .recognition import recognize_lines
        return recognize_lines(encoded)

    def pointer_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None:
        return pointer.pointer_picture(image, frame, size)
    def pointer_fitted_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None:
        return pointer.pointer_fitted_picture(image, frame, size)


class _MacPermissions:
    """`Permissions` over `runtime/permissions.py`."""

    def status(self, checks: dict | None = None) -> dict[str, bool | None]:
        from ..permissions import status
        return status(checks)

    def request(self, name: str, askers: dict | None = None) -> None:
        from ..permissions import request
        return request(name, askers)

    def settings_url(self, name: str) -> str:
        from ..permissions import settings_url
        return settings_url(name)


class _MacSecrets:
    """`Secrets` over `runtime/secrets.py` (the login keychain)."""

    def get(self, name: str, run: Any = subprocess.run, environ: Any = None) -> str | None:
        from ..secrets import get
        return get(name, run, environ)

    def store(self, name: str, value: str, run: Any = subprocess.run) -> bool:
        from ..secrets import store
        return store(name, value, run)


class _MacAudio:
    """`Audio` over `runtime/audio.py` (sounddevice / soundfile: the same on every platform)."""

    def mic(self, device: Any = None) -> Any:
        from ..audio import Mic
        return Mic(device)

    def file_source(self, path: str, realtime: bool = True, tail_s: float = 1.5) -> Any:
        from ..audio import FileSource
        return FileSource(path, realtime, tail_s)


class _MacVoice:
    """`Voice` over the system speech synthesizer and sounddevice (`runtime/host/speech.py`)."""

    def speaker(self) -> Speaker:
        from ..speak import settings
        from .speech import MacSpeaker
        return MacSpeaker(rate=settings().rate)

    def audio_out(self) -> AudioOut:
        from .speech import MacAudioOut
        return MacAudioOut()

    def voices(self) -> list[str]:
        from .speech import installed_voice_languages
        return installed_voice_languages()


class MacHost:
    """The host for macOS: one adapter per protocol of `runtime/host/base.py`.

    Building one is cheap; the accessibility reader is made on the first call that needs it.
    """

    def __init__(self, reader: Any = None):
        self.screen: ScreenReader = _MacScreenReader(reader)
        self.input: Input = _MacInput()
        self.apps: Apps = _MacApps()
        self.browser: Browser = _MacBrowser()
        self.guards: Guards = _MacGuards()
        self.pixels: Pixels = _MacPixels()
        self.clipboard: Clipboard = MacClipboard()
        self.permissions: Permissions = _MacPermissions()
        self.secrets: Secrets = _MacSecrets()
        self.audio: Audio = _MacAudio()
        self.voice: Voice = _MacVoice()
