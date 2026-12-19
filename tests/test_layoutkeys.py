from collections.abc import Iterator
from dataclasses import dataclass

import pytest

from runtime import keys, layout
from runtime.host import events


@dataclass
class Event:
    code: int
    down: bool
    flags: int = 0
    text: str | None = None
    tag: int = 0


class Keyboard:
    kCGEventSourceUserData = 45
    kCGEventFlagMaskCommand = 1 << 20
    kCGEventFlagMaskShift = 1 << 17
    kCGEventFlagMaskAlternate = 1 << 19
    kCGEventFlagMaskControl = 1 << 18

    def __init__(self) -> None:
        self.posted: list[tuple[int | None, Event]] = []
        self.delays: list[float] = []
        self.mapping = {letter: layout.Stroke(keys.KEYCODES[letter], ()) for letter in "autosnp[]-="}

    def active_keymap(self) -> dict[str, layout.Stroke]:
        """Read the selected keys."""
        return self.mapping

    def CGEventCreateKeyboardEvent(self, source: None, code: int, down: bool) -> Event:
        """Create a record of one key transition."""
        return Event(code, down)

    def CGEventKeyboardSetUnicodeString(self, event: object, length: int, text: str) -> None:
        """Check the UTF-16 length before attaching text."""
        assert isinstance(event, Event)
        assert length == len(text.encode('utf-16-le')) // 2
        event.text = text

    def CGEventSetFlags(self, event: object, flags: int) -> None:
        """Record modifier flags."""
        assert isinstance(event, Event)
        event.flags = flags

    def CGEventSetIntegerValueField(self, event: object, field: int, tag: int) -> None:
        """Capture the takeover marker."""
        assert isinstance(event, Event)
        assert field == self.kCGEventSourceUserData
        event.tag = tag

    def CGEventGetIntegerValueField(self, event: object, field: int) -> int:
        """Read the takeover marker."""
        assert isinstance(event, Event)
        assert field == self.kCGEventSourceUserData

        return event.tag

    def CGEventPost(self, tap: int, event: object) -> None:
        """Record a global event."""
        assert isinstance(event, Event)
        self.posted.append((None, event))

    def CGEventPostToPid(self, pid: int, event: object) -> None:
        """Record a targeted event."""
        assert isinstance(event, Event)
        self.posted.append((pid, event))


@pytest.fixture
def keyboard(keyboard_guard) -> Iterator[Keyboard]:
    """Keep all keyboard effects in memory."""
    fake = Keyboard()
    events.use_keyboard(fake, fake.delays.append)
    layout.use(fake)
    keys.acting_on(None)

    try:
        yield fake
    finally:
        keys.acting_on(None)
        layout.use(None)
        events.use_keyboard(keyboard_guard)


@pytest.mark.parametrize(('word', 'codes'), [('autos', [0, 32, 17, 31, 1]), ('punta', [35, 32, 45, 17, 0])])
def test_each_letter_reaches_only_the_target_in_order(keyboard: Keyboard, word: str, codes: list[int]) -> None:
    """Verify both halves of each physical press."""
    assert keys.type_text(word, chunk=1, pid=77)

    assert keyboard.posted == [(77, Event(code, down, tag=keys.MAGIC)) for code in codes for down in (True, False)]
    assert all(keys.is_ours(event) for _, event in keyboard.posted)


def test_stop_leaves_the_first_letter_released(keyboard: Keyboard) -> None:
    """Cancel before the second letter."""
    assert not keys.type_text('autos', chunk=1, should_stop=lambda: bool(keyboard.posted))

    assert [event.down for _, event in keyboard.posted] == [True, False]


def test_missing_letters_use_unicode_and_keep_the_requested_delay(keyboard: Keyboard) -> None:
    """Never substitute the US key for an unmapped character."""
    keyboard.mapping['a'] = layout.Stroke(12, ())

    keys.type_text('ak🙂', chunk=1, delay=0.25, pid=44)

    assert keyboard.delays == [0.25] * 3
    assert keyboard.posted == [
        (44, Event(code, down, text=text, tag=keys.MAGIC))
        for code, text in [(12, None), (0, 'k'), (0, '🙂')] for down in (True, False)
    ]


def test_an_unmapped_shortcut_posts_nothing(keyboard: Keyboard) -> None:
    """Refuse a shortcut missing from a valid layout."""
    with pytest.raises(keys.KeyError_):
        keys.press('cmd+k')

    assert not keyboard.posted


def test_spanish_letters_use_their_physical_keys(keyboard: Keyboard) -> None:
    """Use the Spanish ISO key instead of a Unicode event."""
    keyboard.mapping['ñ'] = layout.Stroke(41, ())

    keys.type_text('ñ', chunk=1)

    assert keyboard.posted == [(None, Event(41, down, tag=keys.MAGIC)) for down in (True, False)]


@pytest.mark.parametrize(('symbol', 'us', 'spanish', 'extra'), [
    ('[', 33, 33, 'alt'), (']', 30, 30, 'alt'), ('-', 27, 44, ''), ('=', 24, 29, 'shift'),
])
def test_shortcuts_follow_a_switch_to_spanish_iso(keyboard: Keyboard, symbol: str, us: int,
                                                  spanish: int, extra: str) -> None:
    """Include the layout modifiers on both events."""
    keys.press('cmd+' + symbol, pid=55)
    keyboard.mapping[symbol] = layout.Stroke(spanish, (extra,) if extra else ())
    keys.press('cmd+' + symbol, pid=55)

    command = keyboard.kCGEventFlagMaskCommand
    flags = {'alt': keyboard.kCGEventFlagMaskAlternate, 'shift': keyboard.kCGEventFlagMaskShift, '': 0}
    assert keyboard.posted == [
        (55, Event(code, down, mask, tag=keys.MAGIC))
        for code, mask in [(us, command), (spanish, command | flags[extra])] for down in (True, False)
    ]


def test_unmodified_presses_respect_the_target(keyboard: Keyboard) -> None:
    """Send both transitions to the pinned process."""
    keys.press('escape', pid=41)

    assert keyboard.posted == [(41, Event(53, down, tag=keys.MAGIC)) for down in (True, False)]


def test_mirrored_escape_releases_on_cancellation(keyboard: Keyboard) -> None:
    """Observe cancellation during an unmodified hardware press."""
    keys.acting_on('com.apple.ScreenContinuity')

    assert not keys.press('escape', should_stop=lambda: bool(keyboard.posted), pid=41)

    assert keyboard.posted == [(None, Event(53, down, tag=keys.MAGIC)) for down in (True, False)]


def test_text_fields_keep_the_fast_path(keyboard: Keyboard) -> None:
    """Use one Unicode pair for the whole chunk."""
    assert keys.type_text('autos')

    assert [event.text for _, event in keyboard.posted] == ['autos', 'autos']


def test_mirrored_phone_uses_us_keys_and_physical_shift(keyboard: Keyboard) -> None:
    """Ignore the Mac layout when forwarding raw phone keys."""
    keys.acting_on('com.apple.ScreenContinuity')
    keyboard.mapping['a'] = layout.Stroke(12, ())

    keys.type_text('A', chunk=1, pid=41)

    assert [(pid, event.code, event.down) for pid, event in keyboard.posted] == [
        (None, 56, True), (None, 0, True), (None, 0, False), (None, 56, False),
    ]


class InputSources:
    def __init__(self) -> None:
        self.current = 1
        self.released: list[int] = []

    def copy_source(self) -> int:
        """Acquire the current source."""
        return self.current

    def read_layout(self, source: int) -> tuple[bytes, int] | None:
        """Simulate missing and broken properties."""
        if source == 3:
            return None

        if source == 4:
            raise RuntimeError('property failure')

        return bytes([source]), 0

    def release(self, source: int) -> None:
        """Track ownership."""
        self.released.append(source)

    def character(self, keyboard: tuple[bytes, int], code: int, modifiers: int) -> str:
        """Move a letter between two input sources."""
        if keyboard[0] == bytes([5]):
            raise OSError('translation failed')

        return 'a' if code == keyboard[0][0] and not modifiers else ''


def test_mac_rechecks_the_source_and_releases_every_copy() -> None:
    """Exercise the production cache across input source changes."""
    sources = InputSources()
    keyboard = layout.MacKeyboardLayout(sources)

    assert keyboard.active_keymap()['a'].keycode == 1
    sources.current = 2
    assert keyboard.active_keymap()['a'].keycode == 2
    sources.current = 3
    assert not keyboard.active_keymap()
    sources.current = 4
    with pytest.raises(RuntimeError, match='property failure'):
        keyboard.active_keymap()

    assert sources.released == [1, 2, 3, 4]


def test_translation_failures_do_not_select_us_keys() -> None:
    """Surface an unexpected bridge failure after releasing the source."""
    sources = InputSources()
    sources.current = 5
    keyboard = layout.MacKeyboardLayout(sources)

    with pytest.raises(OSError, match='translation failed'):
        keyboard.active_keymap()

    assert sources.released == [5]
