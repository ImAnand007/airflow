from __future__ import annotations

from runtime.realtime.runner import Reason, SessionTap
from tests.support.realtime_sends import ControlledBackend, wait_until


def tap_with(backend: ControlledBackend, capacity: int = 16) -> SessionTap:
    tap = SessionTap(backend, lambda kind, data: None, "en")
    tap.enable_outbox(capacity=capacity)

    return tap


def block_next(backend: ControlledBackend, tap: SessionTap, kind: str = "audio") -> None:
    backend.blocked_sends += 1
    if kind == "audio":
        tap.send_audio(b"block")
    else:
        tap.send_text("block")
    assert backend.entered.wait(1.0)


def test_cancel_drops_stale_picture_and_control_but_sends_follow_up_audio() -> None:
    backend = ControlledBackend()
    tap = tap_with(backend)
    try:
        block_next(backend, tap)
        tap.send_picture(b"stale")
        tap.send_text("stale")
        tap.cancel_response()
        tap.send_audio(b"follow-up")
        backend.release.set()
        assert wait_until(lambda: backend.audio == [b"block", b"follow-up"])
    finally:
        backend.release.set()
        tap.close()

    assert backend.pictures == []
    assert backend.texts == []
    assert backend.cancelled == 1


def test_each_queued_call_gets_one_interrupted_answer_after_cancel() -> None:
    backend = ControlledBackend()
    tap = tap_with(backend)
    try:
        block_next(backend, tap)
        tap.answer_tool("done", "done")
        tap.cancel_response()
        tap.answer_tool("stop", "interrupted")
        tap.answer_tool("stop", "interrupted")
        tap.cancel_response()
        backend.release.set()
        assert wait_until(lambda: len(backend.answers) == 2)
    finally:
        backend.release.set()
        tap.close()

    assert backend.answers == [("done", "interrupted"), ("stop", "interrupted")]
    assert backend.cancelled == 1


def test_cancel_replaces_a_queued_result_and_drops_its_picture() -> None:
    backend = ControlledBackend()
    tap = tap_with(backend)
    try:
        block_next(backend, tap)
        tap.begin_turn()
        tap.answer_tool("c1", "done")
        tap.send_picture(b"jpeg")
        tap.flush_turn()
        tap.cancel_response()
        tap.send_audio(b"follow-up")
        backend.release.set()
        assert wait_until(lambda: backend.audio == [b"block", b"follow-up"])
    finally:
        backend.release.set()
        tap.close()

    assert backend.answers == [("c1", "interrupted")]
    assert backend.pictures == []
    assert backend.turns == ["begin", "flush"]
    assert backend.log == ["audio", "cancel", "begin", "answer:c1", "flush", "audio"]


def test_cancel_preserves_an_interrupted_answer_batched_in_a_turn() -> None:
    backend = ControlledBackend()
    tap = tap_with(backend)
    try:
        block_next(backend, tap)
        tap.begin_turn()
        tap.answer_tool("c1", "interrupted")
        tap.flush_turn()
        tap.cancel_response()
        backend.release.set()
        assert wait_until(lambda: backend.answers)
    finally:
        backend.release.set()
        tap.close()

    assert backend.answers == [("c1", "interrupted")]
    assert backend.cancelled == 1


def test_idle_output_turns_do_not_fill_the_outbox() -> None:
    backend = ControlledBackend()
    tap = tap_with(backend, capacity=4)
    try:
        block_next(backend, tap)
        for _ in range(100):
            tap.begin_turn()
            tap.flush_turn()
        assert tap.session_state().ending is None
        backend.release.set()
        assert wait_until(lambda: backend.audio == [b"block"])
    finally:
        backend.release.set()
        tap.close()

    assert backend.turns == []


def test_turn_keeps_begin_answer_picture_and_flush_together() -> None:
    backend = ControlledBackend()
    tap = tap_with(backend)
    try:
        block_next(backend, tap)
        tap.begin_turn()
        tap.answer_tool("c1", "done")
        tap.send_picture(b"jpeg")
        tap.flush_turn()
        tap.send_audio(b"after")
        backend.release.set()
        assert wait_until(lambda: backend.log.count("audio") == 2)
    finally:
        backend.release.set()
        tap.close()

    assert backend.log == ["audio", "begin", "answer:c1", "picture", "flush", "audio"]


def test_send_exception_marks_the_session_failed() -> None:
    backend = ControlledBackend()
    backend.raise_on = "text"
    tap = tap_with(backend)

    tap.send_text("boom")

    assert wait_until(lambda: tap.session_state().ending is Reason.FAILED)
    tap.close(drain=False)


def test_saturation_marks_the_session_failed() -> None:
    backend = ControlledBackend()
    tap = tap_with(backend, capacity=2)
    try:
        block_next(backend, tap)
        assert tap.session_state().ending is None
        tap.send_text("one")
        tap.send_text("two")
        tap.send_text("overflow")
        assert wait_until(lambda: tap.session_state().ending is Reason.FAILED)
    finally:
        backend.release.set()
        tap.close(drain=False)


def test_close_discards_pending_sends_without_waiting_for_a_slow_socket() -> None:
    backend = ControlledBackend()
    tap = tap_with(backend)
    block_next(backend, tap)
    tap.send_text("pending")
    tap.cancel_response()
    tap.close(drain=False)
    backend.release.set()

    assert backend.texts == []
    assert backend.closed is True


def test_service_stop_revokes_queued_audio_and_pictures_before_transmission() -> None:
    backend = ControlledBackend()
    tap = tap_with(backend)
    listening = True
    tap.can_stream = lambda: listening
    try:
        block_next(backend, tap)
        tap.send_audio(b"revoked")
        tap.send_picture(b"revoked")
        listening = False
    finally:
        backend.release.set()
        tap.close(drain=True)

    assert backend.audio == [b"block"]
    assert not backend.pictures


def test_non_draining_close_during_answer_abandons_the_picture_and_continuation() -> None:
    backend = ControlledBackend()
    tap = tap_with(backend)
    backend.blocked_sends += 1
    tap.begin_turn()
    tap.answer_tool("tool", "done")
    tap.send_picture(b"old")
    tap.flush_turn()
    try:
        assert backend.entered.wait(1.0)
        tap.close()
    finally:
        backend.release.set()
    assert wait_until(lambda: bool(backend.answers))
    assert backend.pictures == [] and "flush" not in backend.log


def test_only_the_newest_picture_turn_waits_for_the_socket() -> None:
    backend = ControlledBackend()
    tap = tap_with(backend, capacity=2)
    try:
        block_next(backend, tap)
        for picture in (b"first", b"middle", b"last"):
            tap.begin_turn()
            tap.send_picture(picture)
            tap.flush_turn()
        assert tap.session_state().ending is None
    finally:
        backend.release.set()
        tap.close(drain=True)
    assert backend.pictures == [b"last"]
