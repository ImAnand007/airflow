"""The one interface between the engine and the operating system it runs on.

Freefall runs on macOS today and has to run on Windows and Linux later. Everything that depends
on the operating system, reading another app's accessibility tree, posting a key or a click,
capturing a window, the keychain, the microphone, is named here as a `typing.Protocol`, one
per capability, and implemented for macOS in `runtime/host/mac.py`. The engine talks to a
host; a new platform is a new implementation of these protocols and nothing else.

Why it is written this way:

- **The engine never imports a framework.** A protocol says what a capability does in terms of
  plain data (dicts, lists of points, the action lines' own vocabulary), so a module that
  decides what to do can be imported and tested on any machine. `tests/system/test_host.py` keeps it
  that way: importing an engine module must not load AppKit, Quartz, ApplicationServices,
  Foundation, objc, Vision, mlx or torch.
- **One protocol per capability, not one per module.** `ScreenReader` is the accessibility
  tree, `Input` is the keyboard and the pointer, `Pixels` is what is on the screen, and so on.
  A host is one object with one attribute per protocol (`runtime/host/__init__.py`).
- **The signatures are the ones the engine uses today.** They were read off the existing macOS
  code (`runtime/axtree.py`, `runtime/executor.py`, `runtime/keys.py`, `runtime/scroll.py`,
  `runtime/apps.py`, `runtime/context.py`, `runtime/takeover.py`, `runtime/stop.py`,
  `runtime/activation.py`, `runtime/secure.py`, `runtime/vision.py`, `runtime/permissions.py`,
  `runtime/secrets.py`, `runtime/audio.py`); nothing new is asked of a platform. Where a value
  is a platform object (an AX element, a CGImage, a watcher) the type is `Any`: a host uses
  whatever its platform hands it.

An implementation must guarantee the behaviour each docstring states, and nothing more: a read
that failed returns None or an empty result instead of raising, a watcher whose tap cannot be
installed returns False from `start` instead of pretending it works, and every movement that
can take time asks `should_stop` where the protocol says so.
"""
from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from typing import Any, Protocol

from ..realtime.schema import AudioOut, Speaker
from .levels import UI_LEVEL

# Asked before each step of a long movement: True means the user has taken over, stop now.
ShouldStop = Callable[[], bool]
DEFAULT_CLICK_SETTLE_SECONDS = 0.04


class ScreenReader(Protocol):
    """Another app's accessibility tree, and the attributes of the elements in it.

    This is how the agent sees the screen: which app is in front, the front window's elements
    with their labels and places, the menu bar, and the live element behind a snapshot id. An
    implementation must return plain data (the neutral tree `runtime/axtree.py` walks into a
    `Snapshot`), never raise for a window or an attribute that cannot be read, and let the
    caller ask again after `pump` when an app is slow to answer.
    """

    def front(self) -> dict | None:
        """The app that has the keyboard: {"name", "bundle_id", "pid", "path", ...}, or None."""

    def window(self, pid: int, limits: Any = None) -> tuple[dict, dict]:
        """(info, stats) for the front window of `pid`; info has "title", "tree", "focused"."""

    def menu_tree(self, pid: int, limits: Any = None) -> tuple[dict | None, dict]:
        """(neutral menu-bar tree or None, stats) for `pid`."""

    def attrs(self, handle: Any, names: Sequence[str]) -> dict:
        """The named attributes of one element: {name: plain value or None}."""

    def set_attr(self, handle: Any, name: str, value: Any) -> int | str:
        """Set one attribute; 0 on success, an error code or a string otherwise."""

    def attr_raw(self, handle: Any, name: str) -> Any:
        """One attribute as the platform returns it, None on any failure."""

    def app_element(self, pid: int) -> Any:
        """The root element of an app, for attribute reads and hit-testing."""

    def element_at(self, pid: int, x: float, y: float) -> Any | None:
        """The element of `pid` at a screen point (origin top-left), or None."""

    def perform(self, handle: Any, action: str) -> int:
        """Perform an accessibility action on an element (macOS: "AXPress",
        "AXScrollToVisible"); 0 on success."""

    def set_app_flag(self, pid: int, flag: str, value: bool) -> Any:
        """Ask an app to expose its web content (Electron, Chromium); returns the error code."""

    def pump(self, seconds: float = 0.05) -> None:
        """Let the platform deliver pending notifications for a moment."""

    def trusted(self) -> bool:
        """Whether this process may read other apps (macOS: Accessibility)."""

    def prompt_trust(self) -> bool:
        """Ask the platform to show its permission prompt."""


class Input(Protocol):
    """Synthetic keyboard and pointer events, posted to the whole system.

    Every method takes `should_stop`: a long movement (typing a text, gliding the pointer,
    dragging) asks it before each step and returns False when it was interrupted, so the
    caller can tell a finished action from one the user took over. A single event (a key
    press, a click, one turn of the wheel) is atomic, so a host may ignore `should_stop`
    there; the macOS host does.
    """

    def press(self, combo: str, should_stop: ShouldStop | None = None) -> None:
        """Press and release a key combo ("cmd+l", "enter", "shift+tab")."""

    def type_text(self, text: str, should_stop: ShouldStop | None = None) -> bool:
        """Type any Unicode text; False when stopped part way."""

    def click(self, x: float, y: float, count: int = 1, should_stop: ShouldStop | None = None,
              button: str = "left", settle_s: float = DEFAULT_CLICK_SETTLE_SECONDS) -> bool:
        """Click at a point; count=2 is a double click, button picks left or right, settle_s pauses after.
        False when stopped."""

    def glide_to(self, x: float, y: float, ms: int = 180, should_stop: ShouldStop | None = None) -> bool:
        """Move the pointer to a point along a visible path; False when stopped."""

    def drag(self, x1: float, y1: float, x2: float, y2: float, ms: int = 350,
             should_stop: ShouldStop | None = None) -> bool:
        """Press at (x1, y1), move with the button held to (x2, y2), release; False when stopped."""

    def wheel(self, dy: float, should_stop: ShouldStop | None = None) -> None:
        """One scroll-wheel event, in pixels; positive scrolls up."""

    def pointer_position(self) -> tuple[float, float]:
        """Where the pointer is, in screen points."""

    def release_modifiers(self) -> None:
        """Let go of command, shift, option, control and the left mouse button."""


class Apps(Protocol):
    """The apps installed on this machine, by the names people say.

    The index maps a folded name to the app's path; `resolve` turns a spoken or written name
    into a path, exact first and then fuzzy, because speech recognition misspells names. An
    implementation must not raise when a folder cannot be listed or an app has no name.
    """

    def index(self) -> dict[str, str]:
        """{folded name: app path} for every installed app."""

    def resolve(self, name: str, cutoff: float = 0.72, prefix: bool = True) -> tuple[str, str] | None:
        """(app path, how) for a spoken name; None when nothing is close."""

    def launch(self, path: str) -> bool:
        """Start the app at `path`; True when the launch was requested."""

    def is_browser(self, path: str) -> bool:
        """Whether this app is one of the browsers the agent knows."""

    def default_browser(self) -> str | None:
        """The default browser's app path, or None."""


class Browser(Protocol):
    """The browser in front: going to a page in the tab that is open, and reading its address.

    An implementation must not raise: when it cannot script the browser, `navigate` returns
    None and the caller falls back to opening a new tab, and `front_url` returns None.
    """

    def navigate(self, browser_path: str, url: str) -> str | None:
        """Load `url` in the browser's current tab; "same tab", or None when it could not."""

    def front_url(self, reader: ScreenReader) -> str | None:
        """The address of the page in the front browser window, or None."""


class Guards(Protocol):
    """The pieces that keep the agent from acting on the user: the stop key, the watcher that
    stops it on physical input, the key held to talk, and the secure-input state.

    The watchers are built here and started by the caller; `start` on each returns False when
    the platform will not let it install (a missing permission), never raises. The watchers
    are plain objects with `start()`, `stop()` and the state the engine reads.
    `secure_input_active` must return True when it cannot be asked: an unreadable probe fails
    closed and blocks typing.
    """

    def escape_watcher(self, stop: Any, window_s: float = 0.45,
                       on_stop: Callable[[], None] | None = None) -> Any:
        """A watcher that sets `stop` on a double press of the stop key."""

    def takeover_watcher(self, stop: Any, on_takeover: Callable[[str], None] | None = None) -> Any:
        """A watcher that sets `stop` the moment the user touches the keyboard or the mouse."""

    def hold_key(self, name: str, on_down: Callable[[], None] | None = None,
                 on_up: Callable[[], None] | None = None) -> Any:
        """A watcher for the key held to talk, by its name in the data file."""

    def secure_input_active(self) -> bool:
        """Whether the system says a password field holds the keyboard; True when unknown."""


class Pixels(Protocol):
    """The window read from its pixels, for apps and pages that do not describe themselves.

    `available` says whether the process may look at the screen at all; `window_of` and `grab`
    give a window's place and its image; `read_text` turns that image into text with a place,
    `recognize_lines` reads a previously authorized encoded image, `pointer_picture` prepares a
    window image for the pointer model, and `pointer_fitted_picture` draws the whole window at its
    final size. An implementation must return None or an empty list when it may not look or there
    is no window, never raise.
    """

    def available(self) -> bool:
        """Whether this process may look at the screen."""

    def window_of(self, pid: int) -> tuple[int, list[float]] | None:
        """(window id, [x, y, w, h]) of the frontmost normal window of a process, or None."""

    def grab(self, pid: int) -> tuple[Any, list[float] | None]:
        """(image, frame) of that window, or (None, None)."""

    def grab_window(self, window_number: int) -> object | None:
        """Capture only this native window number, or return None if unsupported."""

    def read_text(self, image: Any, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                  max_words_per_line: int = 8, level: str = UI_LEVEL) -> list[tuple[str, list[float]]]:
        """[(text, [x, y, w, h])] read in the image; boxes are fractions of it, origin top-left.

        `level` selects "ui", "fast" or "accurate".
        """

    def recognize_lines(self, encoded: bytes) -> list[tuple[str, list[float]]]:
        """[(text, [x, y, w, h])] of whole lines in a previously authorized encoded image."""

    def pointer_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None:
        """A window image cropped and scaled to `size` in points, or None when it cannot be made."""

    def pointer_fitted_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None:
        """The whole window drawn directly at its final `size` when its backing matches `frame`, or None."""


class Clipboard(Protocol):
    """The system clipboard, as plain text.

    Nothing the agent copies or reads here leaves the machine. An implementation must return
    None when the clipboard holds no text, and must not raise.
    """

    def get(self) -> str | None:
        """The clipboard's text, or None."""

    def set(self, text: str) -> bool:
        """Replace the clipboard's contents with `text`; False when that failed."""

    def change_count(self) -> int | None:
        """A token that changes when the clipboard contents change, or None."""


class Permissions(Protocol):
    """The permissions the agent needs, and how to ask for them.

    `status` reports True (granted), False (missing) or None (cannot be known) for every name,
    and never raises. `request` shows the platform's own prompt and never raises.
    `settings_url` is where the user can grant it by hand, or an empty string.
    """

    def status(self, checks: dict | None = None) -> dict[str, bool | None]:
        """The state of every permission: True granted, False missing, None unknown."""

    def request(self, name: str, askers: dict | None = None) -> None:
        """Ask the platform for `name`, showing its own prompt."""

    def settings_url(self, name: str) -> str:
        """The settings pane for `name`, or an empty string."""


class Secrets(Protocol):
    """Where an API key comes from: the environment, else the platform's secret store.

    An implementation must return None when the key is nowhere, and never raise. `run` and
    `environ` are injectable, so tests use fakes and never touch the real store.
    """

    def get(self, name: str, run: Any = subprocess.run, environ: Any = None) -> str | None:
        """The key called `name`, or None."""

    def store(self, name: str, value: str, run: Any = subprocess.run) -> bool:
        """Keep the key, replacing an older one; False when it could not be stored."""


class Audio(Protocol):
    """The microphone (or a file) as a stream of 16 kHz mono float32 chunks of 80 ms.

    A source is a context manager and an iterator: `with host.audio.mic() as src: for chunk in
    src: ...`. Audio never leaves the machine. An implementation must block until the next
    chunk is ready.
    """

    def mic(self, device: Any = None) -> Any:
        """The default input device as a stream of chunks."""

    def file_source(self, path: str, realtime: bool = True, tail_s: float = 1.5) -> Any:
        """A wav file as chunks, at real-time speed by default, followed by `tail_s` of silence."""


class Voice(Protocol):
    """Spoken output on this device: a short reply, or realtime audio as it arrives.

    Both stay on the machine: nothing the user hears is sent anywhere. `speaker` synthesizes a
    short reply in a language and picks an installed voice for it, falling back to the system
    voice; `audio_out` plays 16-bit mono PCM from a realtime model without blocking; `voices`
    lists the language codes of the installed voices. A host whose platform cannot synthesize or
    play returns an object whose `say` or `play` does nothing, never raises.
    """

    def speaker(self) -> Speaker:
        """A synthesizer for short spoken replies."""

    def audio_out(self) -> AudioOut:
        """A player for 16-bit mono PCM from a realtime model."""

    def voices(self) -> list[str]:
        """The language codes ("es-AR", "en-US") of the installed voices."""
