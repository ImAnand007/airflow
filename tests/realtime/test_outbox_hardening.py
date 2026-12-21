from __future__ import annotations

import threading
from collections.abc import Callable

from runtime.realtime.outbox import Kind, Outbox
from tests.support.realtime_sends import wait_until


def blocked_send(entered: threading.Event, release: threading.Event,
                 calls: list[str], name: str) -> Callable[[], None]:
    def send() -> None:
        calls.append(name)
        entered.set()
        release.wait(2.0)

    return send


def recorded_send(calls: list[str], name: str) -> Callable[[], None]:
    return lambda: calls.append(name)


def test_cancel_drops_pictures_controls_and_turns_but_keeps_audio_and_terminal_answers() -> None:
    outbox = Outbox(capacity=12)
    entered = threading.Event()
    release = threading.Event()
    calls: list[str] = []
    try:
        outbox.submit(Kind.CONTROL, blocked_send(entered, release, calls, "active"))
        assert entered.wait(1.0)
        outbox.submit(Kind.AUDIO, recorded_send(calls, "audio"))
        outbox.submit(Kind.PICTURE, recorded_send(calls, "picture"))
        outbox.submit(Kind.CONTROL, recorded_send(calls, "control"))
        outbox.submit(Kind.TURN, recorded_send(calls, "turn"))
        outbox.submit(Kind.TERMINAL, recorded_send(calls, "terminal"))
        outbox.cancel(recorded_send(calls, "cancel"))
        release.set()
        assert wait_until(lambda: "terminal" in calls)
    finally:
        release.set()
        outbox.close(drain=False)

    assert calls == ["active", "cancel", "audio", "terminal"]


def test_repeated_cancel_keeps_one_pending_cancel() -> None:
    outbox = Outbox(capacity=8)
    entered = threading.Event()
    release = threading.Event()
    calls: list[str] = []
    try:
        outbox.submit(Kind.AUDIO, blocked_send(entered, release, calls, "active"))
        assert entered.wait(1.0)
        outbox.submit(Kind.AUDIO, recorded_send(calls, "audio"))
        for _ in range(50):
            assert outbox.cancel(recorded_send(calls, "cancel"))
        release.set()
        assert wait_until(lambda: calls.count("cancel") == 1 and "audio" in calls)
    finally:
        release.set()
        outbox.close(drain=False)

    assert calls.count("cancel") == 1
    assert calls.count("audio") == 1


def test_picture_submission_keeps_only_the_latest_queued_picture() -> None:
    outbox = Outbox(capacity=8)
    entered = threading.Event()
    release = threading.Event()
    calls: list[str] = []
    try:
        outbox.submit(Kind.AUDIO, blocked_send(entered, release, calls, "active"))
        assert entered.wait(1.0)
        for name in ("first", "second", "third"):
            outbox.submit(Kind.PICTURE, recorded_send(calls, name))
        release.set()
        assert wait_until(lambda: "third" in calls)
    finally:
        release.set()
        outbox.close(drain=False)

    assert calls == ["active", "third"]


def test_saturation_fails_closed_and_reports_failure_once() -> None:
    failures: list[int] = []
    outbox = Outbox(capacity=2, on_failure=lambda: failures.append(1))
    entered = threading.Event()
    release = threading.Event()
    calls: list[str] = []
    try:
        outbox.submit(Kind.AUDIO, blocked_send(entered, release, calls, "active"))
        assert entered.wait(1.0)
        assert outbox.submit(Kind.CONTROL, recorded_send(calls, "first"))
        assert outbox.submit(Kind.CONTROL, recorded_send(calls, "second"))

        assert outbox.submit(Kind.CONTROL, recorded_send(calls, "overflow")) is False
        assert outbox.submit(Kind.CONTROL, recorded_send(calls, "again")) is False
        release.set()
        assert wait_until(lambda: outbox.is_failed)
        outbox.close(drain=False)
    finally:
        release.set()
        outbox.close(drain=False)

    assert failures == [1]
    assert calls == ["active"]


def test_send_exception_fails_closed_and_discards_later_sends() -> None:
    failures: list[int] = []
    outbox = Outbox(capacity=4, on_failure=lambda: failures.append(1))
    calls: list[str] = []

    def explode() -> None:
        calls.append("explode")
        raise RuntimeError("the socket is gone")

    outbox.submit(Kind.CONTROL, explode)
    outbox.submit(Kind.CONTROL, recorded_send(calls, "later"))
    assert wait_until(lambda: failures == [1])
    outbox.close(drain=False)

    assert outbox.submit(Kind.CONTROL, recorded_send(calls, "after")) is False
    assert calls == ["explode"]


def test_close_without_drain_discards_pending_sends() -> None:
    outbox = Outbox(capacity=8)
    entered = threading.Event()
    release = threading.Event()
    calls: list[str] = []
    try:
        outbox.submit(Kind.AUDIO, blocked_send(entered, release, calls, "active"))
        assert entered.wait(1.0)
        outbox.submit(Kind.CONTROL, recorded_send(calls, "pending"))
        outbox.close(drain=False)
        release.set()
        assert wait_until(lambda: outbox.is_closed)
    finally:
        release.set()
        outbox.close(drain=False)

    assert outbox.submit(Kind.CONTROL, recorded_send(calls, "after")) is False
    assert calls == ["active"]
