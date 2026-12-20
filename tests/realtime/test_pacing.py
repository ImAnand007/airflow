from __future__ import annotations

from runtime.realtime import settings
from runtime.realtime.pacing import Pacing


def test_a_changed_window_is_sent_when_the_person_is_quiet() -> None:
    pacing = Pacing(1.0, clock=lambda: 0.0)

    assert pacing.should_send(b"one", is_user_speaking=False, screen_changed=False)


def test_a_changed_window_is_sent_while_the_person_speaks() -> None:
    pacing = Pacing(1.0, clock=lambda: 0.0)

    assert pacing.should_send(b"one", is_user_speaking=True, screen_changed=False)


def test_the_same_picture_is_never_sent_twice() -> None:
    pacing = Pacing(1.0, clock=lambda: 0.0)

    pacing.note_sent(b"one")

    assert not pacing.should_send(b"one", is_user_speaking=False, screen_changed=False)


def test_the_same_picture_is_not_sent_again_after_the_rate_passes() -> None:
    now = [0.0]
    pacing = Pacing(1.0, clock=lambda: now[0])
    pacing.note_sent(b"one")

    now[0] = 60.0

    assert not pacing.should_send(b"one", is_user_speaking=True, screen_changed=True)


def test_a_changed_window_waits_for_the_named_rate() -> None:
    now = [0.0]
    pacing = Pacing(1.0, clock=lambda: now[0])
    pacing.note_sent(b"one")

    now[0] = 0.99
    assert pacing.is_too_soon()
    assert not pacing.should_send(b"two", is_user_speaking=False, screen_changed=False)

    now[0] = 1.0
    assert pacing.should_send(b"two", is_user_speaking=False, screen_changed=False)


def test_an_action_does_not_bypass_the_rate() -> None:
    now = [0.0]
    pacing = Pacing(1.0, clock=lambda: now[0])
    pacing.note_sent(b"one")

    now[0] = 0.5

    assert not pacing.should_send(b"two", is_user_speaking=False, screen_changed=True)


def test_the_shipped_rate_allows_one_picture_per_second() -> None:
    now = [0.0]
    pacing = Pacing(settings.picture_minimum_gap_seconds(), clock=lambda: now[0])
    pacing.note_sent(b"one")

    now[0] = 1.0

    assert not pacing.is_too_soon()
