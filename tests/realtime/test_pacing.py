from __future__ import annotations

from runtime.realtime.pacing import Pacing


def test_a_changed_screen_is_sent_at_once() -> None:
    pacing = Pacing(2.0, clock=lambda: 0.0)

    assert pacing.should_send(b"one", is_user_speaking=False, screen_changed=True)


def test_the_same_picture_is_never_sent_twice() -> None:
    pacing = Pacing(2.0, clock=lambda: 0.0)

    assert pacing.should_send(b"one", False, True)
    pacing.note_sent(b"one")

    assert not pacing.should_send(b"one", False, True)


def test_a_speaking_user_is_sent_at_most_at_the_named_rate() -> None:
    now = [0.0]
    pacing = Pacing(2.0, clock=lambda: now[0])

    assert pacing.should_send(b"one", is_user_speaking=True, screen_changed=False)
    pacing.note_sent(b"one")

    now[0] = 1.0
    assert pacing.is_too_soon()
    assert not pacing.should_send(b"two", True, False)

    now[0] = 3.0
    assert pacing.should_send(b"two", True, False)


def test_a_quiet_unchanged_screen_is_not_sent() -> None:
    pacing = Pacing(2.0, clock=lambda: 0.0)

    assert not pacing.should_send(b"one", is_user_speaking=False, screen_changed=False)
