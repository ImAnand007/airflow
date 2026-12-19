import threading
from collections.abc import Iterator, Mapping
from string import printable

import pytest

from runtime import layout, screencache
from runtime.host import events, recognition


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


@pytest.fixture(scope="session")
def _session_layout_guard() -> Iterator[_FixedKeyboardLayout]:
    guard = _FixedKeyboardLayout()
    layout.use(guard)
    try:
        yield guard
    finally:
        layout.use(guard)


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
