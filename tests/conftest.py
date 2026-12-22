import threading
from collections.abc import Iterator, Mapping
from string import printable

import pytest

from tests.support.clipboard_guard import ClipboardGuard, guarded_clipboard
from runtime import host, layout, screencache
from runtime.host import appcatalog, devices, events, recognition, taps

_TEST_APP_PATHS = {
    "safari": "/Applications/Safari.app",
    "notes": "/System/Applications/Notes.app",
    "notas": "/System/Applications/Notes.app",
    "voice memos": "/System/Applications/VoiceMemos.app",
    "notas de voz": "/System/Applications/VoiceMemos.app",
    "calendar": "/System/Applications/Calendar.app",
    "calendario": "/System/Applications/Calendar.app",
    "maps": "/System/Applications/Maps.app",
    "mapas": "/System/Applications/Maps.app",
    "music": "/System/Applications/Music.app",
    "calculator": "/System/Applications/Calculator.app",
    "calculadora": "/System/Applications/Calculator.app",
    "finder": "/System/Library/CoreServices/Finder.app",
    "system settings": "/System/Applications/System Settings.app",
}
_TEST_DEFAULT_BROWSER = "/Applications/Safari.app"
_TEST_BROWSER_NAMES = {"safari", "google chrome", "firefox", "brave browser", "microsoft edge", "arc"}


class _BlockedKeyboard:
    kCGEventSourceUserData = 45
    kCGEventFlagMaskCommand = 1 << 20
    kCGEventFlagMaskShift = 1 << 17
    kCGEventFlagMaskAlternate = 1 << 19
    kCGEventFlagMaskControl = 1 << 18

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._attempts: list[str] = []

    def take_attempts(self) -> list[str]:
        """Return and clear the recorded post attempts."""
        with self._lock:
            attempts, self._attempts = self._attempts, []
            return attempts

    def _block(self, method: str) -> None:
        attempt = f"{method} in thread {threading.current_thread().name}"
        with self._lock:
            self._attempts.append(attempt)
        raise AssertionError(f"blocked keyboard or mouse event post: {attempt}")

    def CGEventCreateKeyboardEvent(self, source: object, code: int, down: bool) -> object:
        return object()

    def CGEventKeyboardSetUnicodeString(self, event: object, length: int, text: str) -> None:
        return None

    def CGEventSetFlags(self, event: object, flags: int) -> None:
        return None

    def CGEventSetIntegerValueField(self, event: object, field: int, tag: int) -> None:
        return None

    def CGEventGetIntegerValueField(self, event: object, field: int) -> int:
        return 0

    def CGEventPost(self, tap: int, event: object) -> None:
        self._block("CGEventPost")

    def CGEventPostToPid(self, pid: int, event: object) -> None:
        self._block("CGEventPostToPid")


def _fixed_keymap() -> dict[str, layout.Stroke]:
    keymap: dict[str, layout.Stroke] = {}
    for character in printable:
        if not character.isprintable():
            continue

        strokes = layout.phone_strokes(character)
        if len(strokes) == 1:
            stroke = strokes[0]
            keymap[character] = layout.Stroke(stroke.keycode, stroke.modifiers)

    return keymap


class _FixedKeyboardLayout:
    def __init__(self) -> None:
        self._keymap = _fixed_keymap()
        self.reads = 0

    def active_keymap(self) -> Mapping[str, layout.Stroke]:
        """Return the fixed US keymap and count reads."""
        self.reads += 1
        return self._keymap


class _InactiveObserver:
    heard = 0
    last_at = 0.0

    def start(self) -> bool:
        """Keep observers inactive unless a test supplies its own."""
        return False

    def stop(self) -> None:
        """No observer was installed."""


class _DeniedScreen:
    def is_denied(self) -> bool:
        return True


class _DeniedAccess:
    def is_denied(self) -> bool:
        return True


class _FakeAppCatalog:
    def __init__(self) -> None:
        self.app_paths = dict(_TEST_APP_PATHS)
        self.browser_path = _TEST_DEFAULT_BROWSER

    def index(self) -> dict[str, str]:
        """Return the deterministic installed app inventory."""
        return dict(self.app_paths)

    def default_browser(self) -> str | None:
        """Return the injected browser unless a test installed its own host."""
        try:
            active_host = host.current()
        except NotImplementedError:
            return self.browser_path

        from runtime.host.mac import MacHost
        if isinstance(active_host, MacHost):
            return self.browser_path

        try:
            return active_host.apps.default_browser()
        except NotImplementedError:
            return None

    def default_for_path(self, path: str) -> str | None:
        """Return the folder app of the deterministic inventory."""
        return self.app_paths.get("finder")

    def is_browser(self, app_path: str) -> bool:
        """Return whether the app name is one of the known browsers."""
        bundle_name = app_path.rsplit("/", 1)[-1]
        if bundle_name.endswith(".app"):
            bundle_name = bundle_name[:-4]
        return bundle_name.casefold() in _TEST_BROWSER_NAMES


@pytest.fixture(scope="session")
def _session_app_catalog_guard() -> _FakeAppCatalog:
    return _FakeAppCatalog()


@pytest.fixture(autouse=True)
def app_catalog_guard(_session_app_catalog_guard: _FakeAppCatalog) -> Iterator[_FakeAppCatalog]:
    """Keep deterministic apps and default browser selected in every test."""
    previous = appcatalog.use(_session_app_catalog_guard)
    try:
        yield _session_app_catalog_guard
    finally:
        appcatalog.use(previous)


@pytest.fixture(scope="session", autouse=True)
def _session_capture_guard() -> Iterator[_DeniedScreen]:
    guard = _DeniedScreen()
    recognition.use_screen_access(guard)
    screencache.use_observer(lambda pid: _InactiveObserver())
    try:
        yield guard
    finally:
        if not recognition.is_screen_access_denied():
            pytest.fail("screen access guard was removed during the test session")


@pytest.fixture(scope="session", autouse=True)
def _session_device_guard() -> Iterator[None]:
    taps.use_platform_access(_DeniedAccess())
    devices.use_microphone_access(_DeniedAccess())
    try:
        yield
    finally:
        if not taps.is_platform_access_denied():
            pytest.fail("event platform access guard was removed during the test session")
        if not devices.is_microphone_access_denied():
            pytest.fail("microphone access guard was removed during the test session")


@pytest.fixture(scope="session")
def _session_layout_guard() -> Iterator[_FixedKeyboardLayout]:
    guard = _FixedKeyboardLayout()
    layout.use(guard)
    try:
        yield guard
    finally:
        layout.use(guard)


@pytest.fixture(autouse=True)
def clipboard_guard() -> Iterator[ClipboardGuard]:
    """Keep a fake clipboard selected in every test."""
    with guarded_clipboard() as guard:
        yield guard


@pytest.fixture(autouse=True)
def layout_guard(_session_layout_guard: _FixedKeyboardLayout) -> Iterator[_FixedKeyboardLayout]:
    """Keep the deterministic keyboard layout selected in every test."""
    layout.use(_session_layout_guard)
    try:
        yield _session_layout_guard
    finally:
        layout.use(_session_layout_guard)


@pytest.fixture(scope="session")
def _session_keyboard_guard() -> Iterator[_BlockedKeyboard]:
    guard = _BlockedKeyboard()
    events.use_keyboard(guard)
    try:
        yield guard
    finally:
        attempts = guard.take_attempts()
        events.use_keyboard(guard)
        if attempts:
            pytest.fail("unexpected event post attempts: " + "; ".join(attempts))


@pytest.fixture(autouse=True)
def keyboard_guard(_session_keyboard_guard: _BlockedKeyboard) -> Iterator[_BlockedKeyboard]:
    """Block event posts in every test and report attempts from any thread."""
    events.use_keyboard(_session_keyboard_guard)
    try:
        yield _session_keyboard_guard
    finally:
        events.use_keyboard(_session_keyboard_guard)
        attempts = _session_keyboard_guard.take_attempts()
        if attempts:
            pytest.fail("unexpected event post attempts: " + "; ".join(attempts))


@pytest.fixture(autouse=True)
def _forgetful_world(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> None:
    """No test learns or reads what the person's Mac has learned, unless it turns it on in its own file, and none
    depends on the skills that ship."""
    nowhere = tmp_path_factory.getbasetemp() / "no-world"
    monkeypatch.setenv("FREEFALL_WORLD", "0")
    monkeypatch.setenv("FREEFALL_WORLD_FILE", str(nowhere / "world.yaml"))
    monkeypatch.setenv("FREEFALL_WORLD_BASE", str(nowhere / "base"))
